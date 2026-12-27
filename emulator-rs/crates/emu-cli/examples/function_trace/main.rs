//! Call one function on the booted Dell machine and record its data accesses, its calls and its stack use. `compiler/patchkit/patch.py`
//! runs the same inputs through the stock function and the patched one and compares the two.
//!
//! * `run IMAGE VECTORS [--board FILE] [--inject nested|vector] [--stride N]`: VECTORS is JSON
//!   `[{"name", "entry", "ranges": [[lo, hi]], "pokes": [{"addr", "old"?, "hex"}], "args": [r3..r8], "mem": [{"addr", "hex"}],
//!   "callees": {"ADDR": {"nargs": n, "ptr": {"ARG": len}, "writes": [PTR_ARG, LEN_ARG]}}, "limit": n}]` (`limit`: instructions the
//!   call may take, default 300,000). One JSON line per vector: end, r3, calls and accesses in order
//!   (`MR`/`MW` register space, `R`/`W` RAM outside the stack), stack high water, stack violations, ABI violations.
//!   With `--inject`, the call is repeated with a timer tick before instruction k (every stride-th) and compared with the tick-free run
//!   (accesses of the handler are not part of the trace); one summary per vector.
//! * `census IMAGE SCRIPT LIST [--board FILE]`: the key walk of `emu keys`; for every entry address of LIST (JSON array of numbers) the
//!   number of calls and up to 48 distinct argument tuples r3..r8.
//!
//! Stack rules, applied to the instructions inside `ranges`: a store into the stack area must lie in `[r1, r1 at entry)` (nothing below
//! the stack pointer, nothing in the caller's frame). A store by a callee into the function's frame is allowed only into a buffer passed
//! by pointer (`ptr`) or into the callee's own stack arguments.
#![allow(clippy::too_many_lines, clippy::print_stdout, clippy::indexing_slicing, clippy::cast_possible_truncation)]
#![allow(clippy::many_single_char_names, clippy::format_collect, clippy::items_after_statements)]
use anyhow::{Result, anyhow, bail};
use census::{boot, census};
use emu_aeon_exec::HookAction;
use emu_machine::{BOOT_LIMIT, Delivery, WATCH_READ, WATCH_WRITE, WatchAction};
use input::{STUB, err, load};
use rig::Rig;
use serde_json::{Value, json};
use std::cell::Cell;
use std::rc::Rc;

mod census;
mod input;
mod rig;

fn main() -> Result<()> {
    let a: Vec<String> = std::env::args().collect();
    let opt = |k: &str| a.iter().position(|x| x == k).and_then(|i| a.get(i + 1)).cloned();
    match a.get(1).map(String::as_str) {
        Some("census") if a.len() >= 5 => return census(&a, opt("--board")),
        Some("run") if a.len() >= 4 => {}
        _ => bail!(
            "usage: function_trace run IMAGE VECTORS [--inject nested|vector] [--stride N] | census IMAGE SCRIPT LIST"
        ),
    }
    let inject = opt("--inject");
    let mode = if inject.as_deref() == Some("vector") { Delivery::Vector } else { Delivery::Nested };
    let stride: u64 = opt("--stride").map_or(1, |s| s.parse().unwrap_or(1));
    let (mut m, board) = boot(&a[2], opt("--board"))?;
    let handler = board.interrupt.handler.ok_or_else(|| anyhow!("board has no tick handler"))?;
    let at = m.main_loop().map_err(err)?;
    m.run_until(&[at], BOOT_LIMIT).map_err(err)?;
    m.set_interrupt_delivery(mode);
    let (stub_hits, handler_hits) = (Rc::new(Cell::new(0u64)), Rc::new(Cell::new(0u64)));
    for (addr, c) in [(STUB, &stub_hits), (handler, &handler_hits)] {
        let c = Rc::clone(c);
        m.cpu.add_hook(
            addr,
            Box::new(move |_, _| {
                c.set(c.get() + 1);
                Ok(HookAction::Run)
            }),
        );
    }
    let snap = m.snapshot();
    m.set_watch_cap(1_000_000);
    m.add_watch(0, u32::MAX, WATCH_READ | WATCH_WRITE, WatchAction::Log).map_err(err)?;
    let mut rig = Rig { m, mode, snap, stub_hits };
    for v in load(&a[3])? {
        let base = rig.call(&v, None)?;
        if inject.is_none() {
            println!(
                "{}",
                json!({"name": v.name, "fault": base.fault, "r3": base.r3, "steps": base.steps, "in_ranges": base.in_ranges,
                       "highwater": base.highwater, "frame": base.frame, "stack": base.stack.iter().take(5).collect::<Vec<_>>(),
                       "abi": base.abi, "events": base.events})
            );
            continue;
        }
        if base.fault.is_some() {
            println!("{}", json!({"name": v.name, "skipped": base.fault}));
            continue;
        }
        let (mut trials, mut ticks, mut hfault, mut unclean, mut bad) = (0u64, 0u64, 0u64, 0u64, vec![]);
        let mut k = 0;
        while k < base.steps {
            let t = rig.call(&v, Some(k))?;
            k += stride;
            if t.handler_fault {
                hfault += 1;
                continue;
            }
            trials += 1;
            ticks += u64::from(t.ticked);
            unclean += u64::from(t.handler_unclean);
            // the handler may change RAM the function later reads (the tick counter), so loads are not compared
            let keep = |e: &[Value]| e.iter().filter(|x| x[0] != "R").cloned().collect::<Vec<_>>();
            let same = t.r3 == base.r3 && keep(&t.events) == keep(&base.events);
            if !same || t.fault.is_some() || !t.abi.is_empty() || !t.stack.is_empty() {
                let (x, y) = (keep(&t.events), keep(&base.events));
                let first = x.iter().zip(&y).position(|(p, q)| p != q).unwrap_or(x.len().min(y.len()));
                bad.push(json!({"k": k - stride, "r3": [t.r3, base.r3], "fault": t.fault, "abi": t.abi, "stack": t.stack.first(),
                                "first_diff": first, "got": x.get(first), "want": y.get(first), "len": [x.len(), y.len()]}));
            }
        }
        println!(
            "{}",
            json!({"name": v.name, "steps": base.steps, "trials": trials, "ticks": ticks, "handler_faults": hfault,
                   "handler_not_transparent": unclean, "mismatch": bad.len(), "first": bad.iter().take(3).collect::<Vec<_>>()})
        );
    }
    Ok(())
}
