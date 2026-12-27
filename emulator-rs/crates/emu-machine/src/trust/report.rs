//! Builds the `emu.trust/1` document from the recorder and the machine as it stands.

use super::Recorder;
use super::access::{Read, Source, Write};
use super::run_notes;
use crate::machine::Machine;
use emu_aeon_decode::{BranchInsn, Insn, decode};
use emu_bus::rules::BDMA;
use emu_bus::{RegProbe, XC_BANK};
use emu_core::Addr;
use serde_json::{Value, json};

const SCHEMA: &str = "emu.trust/1";
const LIMITS: [&str; 5] = [
    "coverage and branch outcomes are of this run's inputs only",
    "data-flow marks follow register and RAM copies, not addresses, branches, hooks or DMA; no mark proves nothing",
    "loads and stores made by hooks and by DMA are not observed",
    "static instruction list is a linear sweep of the range (data inside a range is counted as instructions)",
    "nothing here is evidence about hardware behaviour, timing or caches",
];

/// The report.
#[derive(Clone, Debug, PartialEq)]
pub struct TrustReport(Value);

impl TrustReport {
    /// Adds a line to `run`.
    pub(super) fn note_run(&mut self, line: String) {
        if let Some(run) = self.0.get_mut("run").and_then(Value::as_array_mut) {
            run.push(Value::String(line));
        }
    }

    /// The `emu.trust/1` document.
    #[must_use]
    pub fn to_json(&self) -> Value {
        self.0.clone()
    }

    /// The readable form.
    #[must_use]
    pub fn text(&self) -> String {
        super::render::text(&self.0)
    }

    /// `not_executed`, `executed_no_assumed_inputs` or `executed_with_assumed_inputs`.
    #[must_use]
    pub fn verdict(&self) -> &str {
        self.0.get("verdict").and_then(Value::as_str).unwrap_or("not_executed")
    }
}

/// One range after the sweep.
struct Swept {
    total: u64,
    executed: u64,
    detail: Value,
    branches: Vec<Value>,
}

fn sweep(m: &Machine, rec: &Recorder, lo: u32, hi: u32) -> Swept {
    let bytes = m.read_memory(lo, (hi - lo) as usize).unwrap_or_default();
    let mut s = Swept { total: 0, executed: 0, detail: Value::Null, branches: Vec::new() };
    let mut never: Vec<(u32, u32)> = Vec::new();
    let mut pc = lo;
    while pc < hi {
        let window = bytes.get((pc - lo) as usize..).unwrap_or(&[]);
        let Ok((insn, len)) = decode(Addr::new(pc), window.get(..4).unwrap_or(window)) else { break };
        let mut next = pc.saturating_add(len as u32);
        // an executed address inside this "instruction" means the sweep is out of step: take up there
        if let Some((at, _)) = rec.counts.range(pc + 1..next.max(pc + 1)).next()
            && !rec.counts.contains_key(&pc)
        {
            next = *at;
        }
        s.total += 1;
        if rec.counts.contains_key(&pc) {
            s.executed += 1;
        } else {
            match never.last_mut() {
                Some(last) if last.1 == pc => last.1 = next,
                _ => never.push((pc, next)),
            }
        }
        if let Insn::Branch(BranchInsn::Flag { .. } | BranchInsn::CondRr { .. } | BranchInsn::CondRi { .. }) = insn {
            let (taken, not_taken) = rec.branches.get(&pc).copied().unwrap_or_default();
            s.branches.push(json!({"pc": pc, "text": insn.to_string(), "taken": taken, "not_taken": not_taken}));
        }
        pc = next;
    }
    s.detail = json!({
        "lo": lo, "hi": hi, "insns_total": s.total, "insns_executed": s.executed,
        "first_insn_count": rec.counts.get(&lo).copied().unwrap_or(0),
        "never_executed": never.iter().map(|(a, b)| json!([a, b])).collect::<Vec<_>>(),
    });
    s
}

fn row_of(r: &RegProbe) -> String {
    let mut parts = Vec::new();
    if let Some(row) = &r.row {
        parts.push(format!("table row {row}"));
    }
    if let Some((range, tag)) = &r.documented {
        parts.push(format!("documented {range} tag {tag}"));
    }
    if parts.is_empty() {
        parts.push("no table row".to_owned());
    }
    parts.join("; ")
}

fn grade(source: Source, tag: Option<char>) -> &'static str {
    match (source, tag) {
        (Source::NeverWritten | Source::PartlyWritten | Source::Refused, _) | (_, Some('U')) => "U",
        _ => "I",
    }
}

fn why(addr: u32, r: &Read) -> String {
    let rules = r.probe.claimants.join(", ");
    let strobe = if r.probe.clear_mask != 0 {
        format!("; strobe bits {:#x} read as 0", r.probe.clear_mask)
    } else {
        String::new()
    };
    let base = match r.source {
        Source::NeverWritten => "nothing ever wrote it: reads 0 because the model has no value".to_owned(),
        Source::PartlyWritten => "some bytes were never written and read 0".to_owned(),
        Source::Fixed => "constant of the board profile (fixed_reads), chosen so the firmware goes on".to_owned(),
        Source::Overlay => "held by an input-signal row or a level event".to_owned(),
        Source::Sequence => "the next value of an event sequence".to_owned(),
        Source::Rule => format!("a behaviour rule answered ({rules})"),
        Source::Device => format!("answered by a model: {}", r.probe.port.unwrap_or("device model")),
        Source::Latched => "what this run wrote earlier; hardware may read back something else".to_owned(),
        Source::Refused => format!("register {addr:#x} is in a protected span: details withheld"),
    };
    base + &strobe
}

fn register_read((addr, size): (u32, u32), r: &Read) -> Value {
    let refused = r.source == Source::Refused;
    let tag = r.probe.documented.as_ref().map(|d| d.1);
    json!({
        "address": addr, "size": size, "kind": r.source.name(), "assumed": r.source.assumed(),
        "grade": grade(r.source, tag), "value": (!refused).then_some(r.value), "values_vary": r.vary,
        "count": r.count, "in_range": r.in_range, "pc": r.pc,
        "row": if refused { "withheld".to_owned() } else { row_of(&r.probe) },
        "why": why(addr, r),
    })
}

/// What consumes a store to this address: the rule or model, if any.
fn consumer(addr: u32, probe: &RegProbe) -> Option<String> {
    if let Some(label) = probe.port {
        return Some(label.to_owned());
    }
    if (BDMA..BDMA + 0x36).contains(&addr) {
        return Some("DMA engine (start or parameter register)".to_owned());
    }
    if addr == XC_BANK {
        return Some("XC sub-bank select".to_owned());
    }
    let inert = |n: &&&str| **n != "fixed-read" && !n.starts_with("self-clear");
    probe.claimants.iter().find(inert).map(|n| format!("rule {n}"))
}

fn register_write((addr, size): (u32, u32), w: &Write) -> Value {
    let by = if w.refused { None } else { consumer(addr, &w.probe) };
    let maybe = if w.probe.unbounded.is_empty() {
        String::new()
    } else {
        format!(" (rule {} may react: it does not say what it claims)", w.probe.unbounded.join(", "))
    };
    json!({
        "address": addr, "size": size, "consumed": by.is_some(),
        "by": by.unwrap_or_else(|| format!("nothing: latched only{maybe}")),
        "count": w.count, "last": (!w.refused).then_some(w.last), "read_back": w.read_back,
        "row": if w.refused { "withheld".to_owned() } else { row_of(&w.probe) }, "pc": w.pc,
    })
}

fn count(items: &[Value], keep: impl Fn(&Value) -> bool) -> u64 {
    items.iter().filter(|v| keep(v)).count() as u64
}

fn taken_of(b: &Value) -> (u64, u64) {
    let get = |k| b.get(k).and_then(Value::as_u64).unwrap_or(0);
    (get("taken"), get("not_taken"))
}

pub(super) fn build(m: &Machine, rec: &Recorder) -> TrustReport {
    let swept: Vec<Swept> = rec.ranges.iter().map(|(lo, hi)| sweep(m, rec, *lo, *hi)).collect();
    let branches: Vec<Value> = swept.iter().flat_map(|s| s.branches.clone()).collect();
    let reads: Vec<Value> = rec.access.reads.iter().map(|(k, r)| register_read(*k, r)).collect();
    let writes: Vec<Value> = rec.access.writes.iter().map(|(k, w)| register_write(*k, w)).collect();
    let ram = run_notes::ram_reads(m, &rec.access.ram);
    let calls: Vec<Value> =
        rec.calls.iter().map(|(t, (n, f))| json!({"target": t, "count": n, "from_range": f})).collect();
    let hooked = run_notes::hooked_calls(m, &rec.calls);
    let assumed = count(&reads, |v| v.get("assumed") == Some(&Value::Bool(true))) + ram.len() as u64;
    let executed: u64 = swept.iter().map(|s| s.executed).sum();
    let verdict = match (executed, assumed, hooked.len()) {
        (0, _, _) => "not_executed",
        (_, 0, 0) => "executed_no_assumed_inputs",
        _ => "executed_with_assumed_inputs",
    };
    let both = count(&branches, |b| taken_of(b).0 > 0 && taken_of(b).1 > 0);
    let never = count(&branches, |b| taken_of(b) == (0, 0));
    TrustReport(json!({
        "schema": SCHEMA,
        "board": m.board().id,
        "ranges": rec.ranges.iter().map(|(a, b)| json!([a, b])).collect::<Vec<_>>(),
        "verdict": verdict,
        "summary": {
            "insns_total": swept.iter().map(|s| s.total).sum::<u64>(),
            "insns_executed": executed,
            "instructions_in_scope": rec.scope_insns,
            "entries": rec.entries,
            "branches_total": branches.len(),
            "branches_both_ways": both,
            "branches_one_way": branches.len() as u64 - both - never,
            "branches_never": never,
            "assumed_reads": assumed,
            "latched_writes": count(&writes, |v| v.get("consumed") == Some(&Value::Bool(false))),
            "hooked_calls": hooked.len(),
            "truncated": rec.truncated || rec.access.truncated,
        },
        "ranges_detail": swept.iter().map(|s| s.detail.clone()).collect::<Vec<_>>(),
        "branches": branches,
        "calls": calls,
        "hooked_calls": hooked,
        "register_reads": reads,
        "ram_reads": ram,
        "register_writes": writes,
        "run": run_notes::run(m),
        "limits": LIMITS,
    }))
}
