//! The `emu.bare.abi/1` object and its text lines (the ABI monitor's report).

use super::abi::{At, Monitor};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fmt::Write;

/// The schema name of the `abi` object.
pub const SCHEMA: &str = "emu.bare.abi/1";

fn at(a: At) -> Value {
    json!({"pc": a.pc, "icount": a.icount})
}

/// Sets `key` of the object `doc`.
pub fn insert(doc: &mut Value, key: &str, value: Value) {
    if let Value::Object(o) = doc {
        o.insert(key.to_owned(), value);
    }
}

/// The monitor's findings as data. `status` is 5 when there is a violation, else 0.
pub fn json(m: &Monitor, func: u32) -> Value {
    let violations: Vec<Value> = m
        .violations
        .iter()
        .map(|v| {
            json!({"kind": v.kind, "pc": v.at.pc, "icount": v.at.icount, "call": v.call,
                   "register": (v.reg != 0 || v.kind == "r0-nonzero").then(|| format!("r{}", v.reg)),
                   "expected": v.expected, "got": v.got})
        })
        .collect();
    let mut regs: BTreeMap<String, usize> = BTreeMap::new();
    let mut words: BTreeMap<u32, usize> = BTreeMap::new();
    let calls: Vec<Value> = m
        .calls
        .iter()
        .map(|c| {
            for r in c.regs_read.keys() {
                *regs.entry(format!("r{r}")).or_insert(0) += 1;
            }
            for w in c.stack_read.keys() {
                *words.entry(*w).or_insert(0) += 1;
            }
            json!({
                "entry": c.entry.map(at), "sp": c.sp, "return_address": c.ret, "depth": c.depth,
                "returned_at_icount": c.returned,
                "registers_read_before_written": c.regs_read.iter()
                    .map(|(r, a)| json!({"register": format!("r{r}"), "pc": a.pc, "icount": a.icount})).collect::<Vec<_>>(),
                "stack_words_read_before_written": c.stack_read.iter()
                    .map(|(w, (len, addr, a))| json!({"word": w, "offset": w * 4, "bytes": len, "addr": addr, "pc": a.pc, "icount": a.icount}))
                    .collect::<Vec<_>>(),
            })
        })
        .collect();
    json!({
        "schema": SCHEMA, "function": func,
        "calls": m.call_count, "returns": m.return_count, "open_calls": m.open_frames(),
        "calls_recorded": calls.len(),
        "violation_total": m.violation_total(),
        "violation_counts": m.counts,
        "violations": violations,
        "argument_use": {"registers": regs, "stack_words": words.iter().map(|(w, n)| (w.to_string(), n)).collect::<BTreeMap<_, _>>()},
        "call_records": calls,
        "status": u8::from(m.violation_total() > 0) * 5,
    })
}

/// Text lines for the plain report.
pub fn text(m: &Monitor, func: u32) -> String {
    let mut o = String::new();
    let _ = writeln!(
        o,
        "abi-check {func:#010x}: {} calls, {} returns, {} open, {} violations",
        m.call_count,
        m.return_count,
        m.open_frames(),
        m.violation_total()
    );
    for v in &m.violations {
        let _ = writeln!(
            o,
            "  {} pc {:#010x} icount {} call {} r{} expected {:#x} got {:#x}",
            v.kind, v.at.pc, v.at.icount, v.call, v.reg, v.expected, v.got
        );
    }
    for (i, c) in m.calls.iter().enumerate().take(8) {
        let regs: Vec<String> = c.regs_read.keys().map(|r| format!("r{r}")).collect();
        let words: Vec<String> = c.stack_read.keys().map(|w| format!("sp+{}", w * 4)).collect();
        let _ = writeln!(o, "  call {i}: reads {} {}", regs.join(","), words.join(","));
    }
    o
}
