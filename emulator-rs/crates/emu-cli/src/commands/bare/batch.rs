//! `emu bare --vectors`: one program, loaded once, run on many input vectors. Between vectors the CPU state is put
//! back and every byte the previous vector wrote is restored (stores are recorded by a write watch over the RAM), so a
//! vector sees what a fresh process would see. If the watch dropped a record the machine is rebuilt instead.

// Register numbers are below 32 by construction (the decoder yields `Reg`, the vector parser checks r1..r31).
#![allow(clippy::indexing_slicing)]

use super::abi::Monitor;
use super::report::{self, Loaded};
use super::vectors::{Vector, VectorFile};
use super::{BareArgs, RigArgs, abi_json, exec, place};
use crate::board::by_name;
use crate::errors::usage;
use emu_aeon_exec::CpuState;
use emu_machine::{BareEnd, BareMachine, WATCH_WRITE, WatchAction};
use serde_json::{Value, json};
use std::collections::BTreeMap;

/// The schema of the batch report.
pub const SCHEMA: &str = "emu.bare.vectors/1";
const RAM_END: u32 = 0x1000_0000;
const WRITE_CAP: usize = 4_000_000;
/// Where the board's untouched RAM is sampled for its fill byte.
const FILL_AT: u32 = 0x0ff0_0000;

struct Rig {
    m: BareMachine,
    loaded: Loaded,
    base: CpuState,
    pristine: Vec<(u32, Vec<u8>)>,
    fill: u8,
}

fn build(a: &BareArgs, bytes: &[u8]) -> anyhow::Result<Rig> {
    let mut m = BareMachine::new(by_name(&a.board)?).map_err(|e| usage(e.to_string()))?;
    let loaded = place(&mut m, a, bytes)?;
    let mut pristine = Vec::new();
    for &(addr, len) in &loaded.ranges {
        pristine.push((addr, m.dump(addr, len).map_err(|e| usage(e.to_string()))?));
    }
    let fill = m.dump(FILL_AT, 1).map_err(|e| usage(e.to_string()))?[0];
    m.machine.set_track_executed(false);
    m.machine.set_watch_cap(WRITE_CAP);
    m.machine.add_watch(0, RAM_END, WATCH_WRITE, WatchAction::Log).map_err(|e| usage(e.to_string()))?;
    let base = m.machine.cpu.state();
    Ok(Rig { m, loaded, base, pristine, fill })
}

impl Rig {
    fn original(&self, addr: u32, len: usize) -> Vec<u8> {
        (0..len as u32)
            .map(|i| {
                let a = addr.wrapping_add(i);
                self.pristine
                    .iter()
                    .find(|(s, d)| a >= *s && ((a - s) as usize) < d.len())
                    .map_or(self.fill, |(s, d)| d.get((a - s) as usize).copied().unwrap_or(self.fill))
            })
            .collect()
    }

    fn put_back(&mut self, ranges: &[(u32, usize)]) {
        for &(addr, len) in ranges {
            let bytes = self.original(addr, len);
            let _ = self.m.load(addr, &bytes);
        }
    }

    fn write_all(&mut self, v: &Vector, file: &VectorFile, dirty: &mut Vec<(u32, usize)>) -> anyhow::Result<()> {
        let fail = |e: emu_core::EmuError| usage(format!("vector {}: {e}", v.id));
        for (reg, value) in &v.args {
            self.m.machine.cpu.r[usize::from(*reg)] = *value;
        }
        let sp = self.m.machine.cpu.r[1];
        let words: Vec<u8> = v.stack.iter().flat_map(|w| w.to_le_bytes()).collect();
        let stack = (!words.is_empty()).then_some((sp, words));
        for (addr, bytes) in file.preload.iter().chain(&v.memory).chain(stack.iter()) {
            self.m.load(*addr, bytes).map_err(fail)?;
            dirty.push((*addr, bytes.len()));
        }
        Ok(())
    }
}

fn reason(end: &BareEnd) -> &'static str {
    match end {
        BareEnd::Park => "park",
        BareEnd::Exit(_) => "exit",
        BareEnd::MaxInsns => "max-insns",
        BareEnd::Fault(_) => "fault",
    }
}

/// What every vector of a run shares.
struct Job<'a> {
    file: &'a VectorFile,
    args: &'a BareArgs,
    rig: &'a RigArgs,
    abi_fn: u32,
}

fn one(rig: &mut Rig, job: &Job, v: &Vector, index: usize) -> anyhow::Result<(Value, u8)> {
    let (file, args, opts, abi_fn) = (job.file, job.args, job.rig, job.abi_fn);
    rig.m.machine.cpu.restore(&rig.base);
    rig.m.reset_ports();
    rig.m.machine.clear_watch_hits();
    let hits_before = rig.m.machine.watch_hit_count();
    let mut dirty = Vec::new();
    rig.write_all(v, file, &mut dirty)?;
    let mut mon = opts.abi_check.then(|| Monitor::new(abi_fn, opts.abi_stack_words));
    let budget = v.max_insns.or(file.max_insns).unwrap_or(args.max_insns);
    let run = exec::run(&mut rig.m, budget, mon.as_mut());
    let mut reads = Vec::new();
    for &(addr, len) in file.read.iter().chain(&v.read) {
        let bytes = rig.m.dump(addr, len).ok();
        reads.push(json!({"addr": addr, "len": len, "hex": bytes.as_deref().map(report::hex)}));
    }
    let console = rig.m.console();
    let cpu = &rig.m.machine.cpu;
    let mut out = json!({
        "index": index, "id": v.id,
        "end": {"reason": reason(&run.end), "status": report::status(&run.end),
                "detail": if let BareEnd::Fault(e) = &run.end { json!(e.to_string()) } else { Value::Null }},
        "exit_code": rig.m.exit_code(), "instructions": run.instructions, "pc": cpu.pc,
        "r3": cpu.r[3], "r4": cpu.r[4],
        "console": {"bytes": console.len(), "hex": report::hex(&console)},
        "reads": reads,
    });
    if opts.all_registers {
        let regs: serde_json::Map<String, Value> =
            cpu.r.iter().enumerate().map(|(k, x)| (format!("r{k}"), json!(x))).collect();
        abi_json::insert(&mut out, "registers", Value::Object(regs));
    }
    let mut status = report::status(&run.end);
    if let Some(m) = &mon {
        abi_json::insert(&mut out, "abi", abi_json::json(m, abi_fn));
        if status == 0 && m.violation_total() > 0 {
            status = 5;
        }
    }
    let stores = rig.m.machine.watch_hit_count() - hits_before;
    let written: Vec<(u32, usize)> = rig.m.machine.watch_hits().iter().map(|h| (h.addr, usize::from(h.size))).collect();
    let complete = stores == written.len() as u64;
    rig.put_back(&written);
    rig.put_back(&dirty);
    abi_json::insert(&mut out, "reset", json!(if complete { "restored" } else { "rebuilt" }));
    Ok((out, status))
}

/// Runs the vector file and prints the report. The process status is the worst vector: 1 fault, 3 budget, 5 ABI violation, 4 exit code.
pub fn run(a: &BareArgs, r: &RigArgs, bytes: &[u8], file: &VectorFile) -> anyhow::Result<u8> {
    let mut rig = build(a, bytes)?;
    let abi_fn = super::abi_target(a, r, bytes, &rig.loaded)?;
    let job = Job { file, args: a, rig: r, abi_fn };
    let (mut results, mut statuses, mut rebuilt) = (Vec::new(), Vec::new(), 0);
    let mut by_reason: BTreeMap<String, usize> = BTreeMap::new();
    let mut insns = 0u64;
    for (i, v) in file.vectors.iter().enumerate() {
        let (out, status) = one(&mut rig, &job, v, i)?;
        if out["reset"] == "rebuilt" {
            rig = build(a, bytes)?;
            rebuilt += 1;
        }
        *by_reason.entry(out["end"]["reason"].as_str().unwrap_or("?").to_owned()).or_insert(0) += 1;
        insns += out["instructions"].as_u64().unwrap_or(0);
        statuses.push(status);
        results.push(out);
    }
    let worst = [1, 3, 5, 4].into_iter().find(|s| statuses.contains(s)).unwrap_or(0);
    let l = &rig.loaded;
    println!(
        "{}",
        json!({
            "schema": SCHEMA, "vector_schema": super::vectors::SCHEMA, "board": rig.m.machine.board().id,
            "image": {"path": l.path, "format": l.format, "entry": l.entry, "sp": l.sp,
                      "ranges": l.ranges.iter().map(|(x, n)| json!({"addr": x, "len": n})).collect::<Vec<_>>()},
            "vectors": results,
            "summary": {"count": file.vectors.len(), "by_reason": by_reason, "instructions": insns,
                        "machine_rebuilds": rebuilt, "status": worst},
        })
    );
    Ok(worst)
}
