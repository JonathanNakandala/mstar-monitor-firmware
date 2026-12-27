//! Replay from a fresh boot, delta-debugging minimisation and the reproducer files (`emu test` scenarios).

use crate::harness::{Finding, Harness};
use serde_json::{Value, json};
use std::collections::HashSet;
use std::path::Path;
use std::time::Instant;

const TRIALS: usize = 120;
const SECONDS: u64 = 600;

/// The requests after the load: a case, and whether the main-loop check follows it.
#[derive(Clone)]
pub(crate) struct Case {
    pub ops: Vec<Value>,
    pub liveness: bool,
}

/// Runs `case` from a fresh load. The finding and the number of ops that showed it (all of them when it came from the
/// liveness or stack check). With `cover`, the executed addresses are added to it.
pub(crate) fn replay(h: &mut Harness, case: &Case, cover: Option<&mut HashSet<u32>>) -> Option<(Finding, usize)> {
    if let Err(e) = h.fresh() {
        return Some((Finding { kind: "load", signature: e.clone(), detail: e }, 0));
    }
    let mut found = None;
    for (i, op) in case.ops.iter().enumerate() {
        if let Err(f) = h.ask(op) {
            found = Some((f, i + 1));
            break;
        }
    }
    if let Some(c) = cover {
        c.extend(h.server.executed());
    }
    if found.is_none() {
        let n = case.ops.len();
        let end = if case.liveness { h.alive() } else { Ok(()) };
        found = end.and_then(|()| h.stack_check()).err().map(|f| (f, n));
    }
    found
}

fn shows(h: &mut Harness, case: &Case, want: &Finding) -> usize {
    match replay(h, case, None) {
        Some((f, n)) if f.kind == want.kind && f.signature == want.signature => n.max(1),
        _ => 0,
    }
}

/// Drops chunks while the same finding stays. The second value: whether the whole case showed it again from a fresh boot.
fn minimise(h: &mut Harness, mut case: Case, want: &Finding) -> (Case, bool) {
    let n = shows(h, &case, want);
    if n == 0 {
        return (case, false);
    }
    case.ops.truncate(n);
    // the end of a long path alone often does it, and each such trial is short
    let mut tail = 2;
    while tail < case.ops.len() {
        let mut end = case.clone();
        end.ops.drain(..end.ops.len() - tail);
        let n = shows(h, &end, want);
        if n > 0 {
            end.ops.truncate(n);
            case = end;
            break;
        }
        tail *= 2;
    }
    let (start, mut trials) = (Instant::now(), 0);
    let mut chunk = (case.ops.len() / 2).max(1);
    let within = |t: usize| t < TRIALS && start.elapsed().as_secs() < SECONDS;
    while chunk > 0 && within(trials) {
        let (mut i, mut removed) = (0, false);
        while i < case.ops.len() && within(trials) {
            let mut smaller = case.clone();
            smaller.ops.drain(i..(i + chunk).min(smaller.ops.len()));
            trials += 1;
            let n = shows(h, &smaller, want);
            if n > 0 {
                smaller.ops.truncate(n);
                case = smaller;
                removed = true;
            } else {
                i += chunk;
            }
        }
        if !removed {
            chunk /= 2;
        }
    }
    (case, true)
}

/// The scenario text: load, the ops, then what should hold.
fn scenario(h: &Harness, case: &Case, name: &str, kind: &str) -> String {
    let mut lines =
        vec![json!({"scenario": name, "description": "fuzzer reproducer", "needs": [h.load["image"]]}), h.load.clone()];
    if h.stack {
        lines.push(json!({"op": "stack", "action": "start"}));
    }
    lines.extend(case.ops.iter().cloned());
    if case.liveness {
        lines.extend(h.liveness_ops());
    }
    if kind == "ddc-hang" {
        // a hang is a result, not a stop: the last request is the message that hung
        lines
            .push(json!({"expect": "result", "path": "ended", "equals": "replied", "name": "the DDC handler answers"}));
    }
    lines.push(json!({"expect": "no_halt", "name": "no stop"}));
    if h.stack {
        lines.push(json!({"op": "stack", "action": "report"}));
        lines.push(json!({"expect": "result", "path": "violations", "equals": 0, "name": "stack"}));
    }
    lines.iter().map(|l| l.to_string() + "\n").collect()
}

/// Minimises and writes `<name>.jsonl` and `<name>.txt`. The machine is left in an unknown state.
pub(crate) fn save(h: &mut Harness, out: &Path, name: &str, case: Case, f: &Finding) -> std::io::Result<String> {
    let whole = case.ops.len();
    let (small, again) = minimise(h, case, f);
    std::fs::create_dir_all(out)?;
    std::fs::write(out.join(format!("{name}.jsonl")), scenario(h, &small, name, f.kind))?;
    let line = format!(
        "{name} kind={} signature={:?} reproduced_from_boot={again} ops={} (from {whole}) liveness={}",
        f.kind,
        f.signature,
        small.ops.len(),
        small.liveness
    );
    std::fs::write(out.join(format!("{name}.txt")), format!("{line}\n\n{}\n", f.detail))?;
    Ok(line)
}

/// The case of a reproducer file: everything between the load and the checks.
pub(crate) fn read(path: &Path) -> std::io::Result<Case> {
    let text = std::fs::read_to_string(path)?;
    let ops = text
        .lines()
        .filter_map(|l| serde_json::from_str::<Value>(l).ok())
        .filter(|v| v["op"].as_str().is_some_and(|o| o != "load" && o != "stack"))
        .collect();
    Ok(Case { ops, liveness: false })
}
