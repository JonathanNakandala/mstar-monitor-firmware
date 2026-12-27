//! Walk through the Dell's menus with the program patched in memory. A tool of `compiler/patchkit/patch.py`.
//!
//! `IMAGE SCRIPT [--pokes FILE] [--funcs FILE] [--args-log FILE] [--osd-log FILE] [--slice N]`
//! * The machine boots the stock flash image up to the entry of the program, which is unpacked in memory by then. The bytes of `--pokes`
//!   are written over it, if the bytes there are the expected ones. Then it runs to the main loop and through the key script. The flash
//!   image is not changed, so no checksum has to be.
//! * pokes: `[{"addr", "old": hex, "new": hex}, ...]`
//! * funcs: `[{"name", "addr", "size"}, ...]`: calls and executed instructions of each are counted and printed as one `counts {...}` line
//! * args-log: every call of a counted function with its first three arguments, `[[name, r3, r4, r5], ...]`
//! * osd-log: what was drawn, for `emu osd render IMAGE --log FILE --osd-frames`. It holds the maker's texts and pictures: keep it below
//!   `.mstarfw/`.
//!
//! A read of a register that the board file does not list stops the run, as with `emu keys`.
#![allow(
    clippy::too_many_lines,
    clippy::print_stdout,
    clippy::print_stderr,
    clippy::indexing_slicing,
    clippy::needless_pass_by_value
)]
use anyhow::{Context, Result, anyhow, bail};
use emu_keys::{Cmd, Driver, Observed, Probe, parse};
use emu_machine::{APP_ENTRY, BOOT_LIMIT, Machine, embedded};
use emu_osd::log::{Entry, to_json};
use emu_osd::{OsdMap, hook};
use serde_json::{Value, json};
use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use std::rc::Rc;

fn hex(s: &str) -> Result<Vec<u8>> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).map_err(|e| anyhow!("{e}"))).collect()
}

fn num(v: &Value) -> u32 {
    v.as_u64().unwrap_or(0) as u32
}

fn read_json(path: &str) -> Result<Vec<Value>> {
    let v: Value = serde_json::from_slice(&emu_core::dump::read(path).with_context(|| path.to_owned())?)?;
    v.as_array().cloned().ok_or_else(|| anyhow!("{path}: not an array"))
}

fn probe(map: &OsdMap) -> Probe {
    let names = [
        (0x10, "picture"),
        (0x17, "shortcut-bar"),
        (0x18, "main-menu"),
        (0x1c, "panel"),
        (0x20, "menu-panel"),
        (0x21, "personalize-panel"),
        (0x22, "others-panel"),
        (0x02, "no-signal"),
    ];
    Probe {
        ui_state: map.ui_state,
        page_var: map.page_var,
        focus_word: map.focus_word,
        names: names.iter().map(|(v, n)| (*v, (*n).to_owned())).collect(),
    }
}

struct Counter {
    name: String,
    addr: u32,
    size: u32,
    calls: Rc<Cell<u64>>,
    insns: Rc<Cell<u64>>,
}

type ArgLog = Rc<RefCell<Vec<(String, [u32; 3])>>>;

fn install_counters(m: &mut Machine, funcs: &[Value], args: &ArgLog) -> Vec<Counter> {
    let mut out = vec![];
    for f in funcs {
        let (addr, size) = (num(&f["addr"]), num(&f["size"]));
        let (calls, insns) = (Rc::new(Cell::new(0)), Rc::new(Cell::new(0)));
        for a in addr..addr + size {
            let (c, i) = (Rc::clone(&calls), Rc::clone(&insns));
            let (entry, log, name) = (a == addr, Rc::clone(args), f["name"].as_str().unwrap_or("?").to_owned());
            m.add_call_hook(a, move |r, _pc| {
                i.set(i.get() + 1);
                if entry {
                    c.set(c.get() + 1);
                    log.borrow_mut().push((name.clone(), [r[3], r[4], r[5]]));
                }
                Ok(0)
            });
        }
        out.push(Counter { name: f["name"].as_str().unwrap_or("?").to_owned(), addr, size, calls, insns });
    }
    out
}

fn main() -> Result<()> {
    let a: Vec<String> = std::env::args().collect();
    if a.len() < 3 {
        bail!(
            "usage: menu_walk IMAGE SCRIPT [--pokes FILE] [--funcs FILE] [--args-log FILE] [--osd-log FILE] [--slice N]"
        );
    }
    let opt = |k: &str| a.iter().position(|x| x == k).and_then(|i| a.get(i + 1)).cloned();
    let flash = emu_core::dump::read(&a[1])?;
    let board = embedded("dell-up2718q").map_err(|e| anyhow!("{e}"))?;
    let map = OsdMap::for_board(&board.id).ok_or_else(|| anyhow!("no OSD map"))?;
    let mut m = Machine::from_board(&flash, board).map_err(|e| anyhow!("{e}"))?;
    m.run_until(&[APP_ENTRY], BOOT_LIMIT).map_err(|e| anyhow!("boot to the application entry: {e}"))?;
    let mut poked = 0usize;
    if let Some(p) = opt("--pokes") {
        for r in read_json(&p)? {
            let (addr, old, new) =
                (num(&r["addr"]), hex(r["old"].as_str().unwrap_or(""))?, hex(r["new"].as_str().unwrap_or(""))?);
            let have = m.read_memory(addr, old.len()).map_err(|e| anyhow!("{e}"))?;
            if have != old {
                bail!("poke at {addr:#x}: the application bytes there are not the guarded ones; nothing written");
            }
            m.write_memory(addr, &new).map_err(|e| anyhow!("{e}"))?;
            poked += new.len();
        }
    }
    let arg_log: ArgLog = Rc::default();
    let counters = opt("--funcs")
        .map(|p| read_json(&p).map(|f| install_counters(&mut m, &f, &arg_log)))
        .transpose()?
        .unwrap_or_default();
    let at = m.main_loop().map_err(|e| anyhow!("{e}"))?;
    m.run_until(&[at], BOOT_LIMIT).map_err(|e| anyhow!("boot to the main loop: {e}"))?;
    println!("booted: icount {} poked {poked} bytes", m.cpu.icount);
    let log = hook::install(&mut m, &map).map_err(|e| anyhow!("{e}"))?;
    let slice = opt("--slice").map_or(250, |s| s.parse().unwrap_or(250));
    let mut driver = Driver::start(&mut m, probe(&map), slice).map_err(|e| anyhow!("{e}"))?;
    let cmds: Vec<Cmd> = parse(&String::from_utf8(emu_core::dump::read(&a[2])?)?).map_err(|e| anyhow!("{e}"))?;
    for cmd in &cmds {
        let mut marks = vec![];
        driver
            .exec(&mut m, cmd, &mut |o| match o {
                Observed::Mark(l, r) => {
                    println!("mark {l}: {}", r.line());
                    marks.push((l.to_owned(), r.clone()));
                }
                Observed::State(r) => println!("state {}", r.line()),
                Observed::Posted(n) => println!("post {n}"),
                Observed::Slice(_) => {}
            })
            .map_err(|e| anyhow!("{e}"))?;
        for (label, r) in marks {
            log.push(Entry::Mark { label, tick: m.now().unwrap_or(0), ui: r.ui });
        }
    }
    let end = driver.record(&mut m).map_err(|e| anyhow!("{e}"))?;
    driver.close(&mut m);
    println!("done {}", end.line());
    let counts: BTreeMap<String, Value> = counters
        .iter()
        .map(|c| {
            (
                c.name.clone(),
                json!({"addr": c.addr, "size": c.size, "calls": c.calls.get(), "instructions": c.insns.get()}),
            )
        })
        .collect();
    println!("counts {}", serde_json::to_string(&counts)?);
    if let Some(p) = opt("--args-log") {
        let rows: Vec<Value> = arg_log.borrow().iter().map(|(n, r)| json!([n, r[0], r[1], r[2]])).collect();
        std::fs::write(&p, serde_json::to_vec(&rows)?)?;
        println!("args log: {} calls -> {p}", rows.len());
    }
    if let Some(p) = opt("--osd-log") {
        let entries = log.entries();
        std::fs::write(&p, serde_json::to_vec(&to_json(&m.board().id, &entries, true))?)?;
        println!("osd log: {} entries ({} dropped) -> {p}", entries.len(), log.dropped());
    }
    Ok(())
}
