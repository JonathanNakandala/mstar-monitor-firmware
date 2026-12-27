//! The proposal file (`emu.discover/1`) and the readable summary.

use crate::hooks::Candidate;
use crate::model::{Model, Proposal, UnknownRead};
use crate::run::End;
use crate::session::Report;
use serde_json::{Value, json};

/// Candidates per hook in the readable summary (the proposal file has all).
const TEXT_PER_HOOK: usize = 8;

/// The schema name of the proposal file.
pub const SCHEMA: &str = "emu.discover/1";

fn model_json(m: Model) -> Value {
    match m {
        Model::Latch => json!({"kind": "latch"}),
        Model::Fixed(v) => json!({"kind": "fixed_read", "value": format!("{v:#x}")}),
        Model::SelfClear(v) => json!({"kind": "self_clear", "mask": format!("{v:#x}")}),
    }
}

fn read_json(r: &UnknownRead) -> Value {
    json!({
        "address": format!("{:#010x}", r.address), "width": r.width, "pc": format!("{:#x}", r.pc), "icount": r.icount,
        "pc_is_load": r.exact, "row_exists": r.row_exists, "caller_return": r.caller.map(|c| format!("{c:#x}")), "in_tick_handler": r.in_isr, "class": r.class.name(), "reads": r.count,
        "reads_at_first_pc": r.count_at_pc, "other_pcs": r.other_pcs.iter().map(|p| format!("{p:#x}")).collect::<Vec<_>>(),
        "first_value": format!("{:#x}", r.value), "written_by_firmware": r.written, "context": r.context,
        "tests": r.usage.tests.iter().map(|t| json!({"mask": format!("{:#x}", t.mask), "shift": t.shift, "cond": t.cond.name(), "imm": t.imm})).collect::<Vec<_>>(),
        "branch": r.usage.branch.map(|b| json!({"at": format!("{:#x}", b.at), "target": format!("{:#x}", b.target), "taken_when_test_true": b.taken_when_true, "back_edge": b.back_edge, "fall_through_jumps_back": b.fall_back_jump.is_some()})),
    })
}

fn proposal_json(p: &Proposal) -> Value {
    json!({
        "id": p.id, "status": "proposed", "address": format!("{:#010x}", p.address), "access": p.access, "phase": p.phase,
        "assumed_zero": p.access.contains('r'), "class": p.class.name(), "model": model_json(p.model), "source": p.source,
        "grade": p.grade.to_string(), "needs_review": p.needs_review, "closed": p.closed, "evidence": p.evidence,
        "borrowed": p.borrowed.iter().map(|b| json!({"board": b.board, "access": b.access, "phase": b.phase, "fixed": b.fixed.map(|v| format!("{v:#x}")), "self_clear": b.self_clear.map(|v| format!("{v:#x}"))})).collect::<Vec<_>>(),
    })
}

fn end_text(e: &End) -> String {
    match e {
        End::Budget => "budget used up".to_owned(),
        End::PollBlocked { address, pc } => format!("poll at pc {pc:#x} on {address:#010x} needs a model"),
        End::Error(m) => format!("stopped: {m}"),
    }
}

fn tail_text(r: &Report) -> String {
    let t = &r.run.tail;
    let last =
        t.last_bus.map_or("no register access".to_owned(), |b| format!("last register access at instruction {b}"));
    let mut s = format!(
        "end state: {} ({last}; {} distinct code blocks in the last window)\n",
        t.state.name(),
        t.distinct_blocks
    );
    for (a, pc, n) in &r.run.polled_sites {
        s.push_str(&format!("polled site: {a:#010x} at pc {pc:#x} read {n} times (counted as the poll limit counts) and the run went on\n"));
    }
    if let End::PollBlocked { address, .. } = r.run.end
        && !crate::closed::is_closed(&r.board, address)
    {
        s.push_str("stalled: a person must model this poll, or rerun with a larger --poll-stop (it may clear slowly) or --rounds with --apply (the poll limit grows by itself)\n");
    }
    s
}

/// Which part of the program a loop candidate lies in (`null` for the other hooks).
fn part(r: &Report, c: &Candidate) -> Value {
    match (c.seen, r.facts.main_entry, r.run.flow.main_from) {
        (None, ..) => Value::Null,
        (Some(_), None, _) => json!("unknown"),
        (Some(s), _, Some(from)) if s.first >= from => json!("main program"),
        _ => json!("start-up code"),
    }
}

/// The proposal file.
#[must_use]
pub fn to_json(r: &Report) -> Value {
    let hooks: Vec<Value> = r.candidates.iter().map(|c| json!({"hook": c.hook, "address": format!("{:#x}", c.address), "grade": c.grade.to_string(), "status": "candidate", "part": part(r, c), "evidence": c.evidence})).collect();
    json!({
        "schema": SCHEMA, "board": r.board,
        "run": {"instructions": r.run.icount, "end": end_text(&r.run.end), "pc": format!("{:#x}", r.run.pc), "entered": r.facts.entered.iter().map(|(n, a, at)| json!({"part": n, "address": format!("{a:#x}"), "instruction": at, "guessed_address": r.facts.guessed})).collect::<Vec<_>>(), "overlay_rows": r.overlay_rows, "overlay_rows_unmodelled": r.overlay_unmodelled, "pm_peer": r.pm_peer, "previous_instructions": r.previous, "tail": {"state": r.run.tail.state.name(), "last_register_access_instruction": r.run.tail.last_bus, "distinct_blocks_in_last_window": r.run.tail.distinct_blocks}, "polled_sites": r.run.polled_sites.iter().map(|(a, pc, n)| json!({"address": format!("{a:#010x}"), "pc": format!("{pc:#x}"), "reads_at_pc": n})).collect::<Vec<_>>()},
        "unknown_reads": r.run.reads.iter().map(read_json).collect::<Vec<_>>(),
        "proposals": r.proposals.iter().map(proposal_json).collect::<Vec<_>>(),
        "hook_candidates": hooks, "borrowed_from": r.known,
    })
}

/// The details, below the summary of `words`: the progress line, the unknown reads in order with class and proposal, the hook candidates.
#[must_use]
pub fn text(r: &Report) -> String {
    let mut s = format!("discover {}: {} instructions, {}\n", r.board, r.run.icount, end_text(&r.run.end));
    let prev = r.previous.map_or(String::new(), |p| format!(" (last applied run reached {p})"));
    s.push_str(&format!("progress: instructions reached {}{prev}; overlay rows {} (modelled {}, unmodelled grade U {}); unknown reads this run {}; unknown writes {}\n", r.run.icount, r.overlay_rows, r.overlay_rows - r.overlay_unmodelled, r.overlay_unmodelled, r.run.reads.len(), r.run.writes.len()));
    s.push_str(&tail_text(r));
    s.push_str(&format!(
        "{}\n",
        r.pm_peer.as_deref().unwrap_or(
            "pm peer: none (the board profile has no pm_peer group; PM mailbox polls fall back to the latch)"
        )
    ));
    if let Some(u) = r.run.reads.first() {
        s.push_str(&format!(
            "next unknown: {:#010x} at pc {:#x}, instruction {}, class {}\n",
            u.address,
            u.pc,
            u.icount,
            u.class.name()
        ));
    }
    for (u, p) in r.run.reads.iter().zip(&r.proposals) {
        let m = match p.model {
            Model::Latch => "latch default".to_owned(),
            Model::Fixed(v) => format!("fixed read {v:#x}"),
            Model::SelfClear(v) => format!("self-clear mask {v:#x}"),
        };
        let flag = if p.needs_review { " NEEDS REVIEW" } else { "" };
        s.push_str(&format!(
            "  {} {:#010x} w{} pc {:#x} #{} {:<16} [{}] {m} ({}){flag}\n      {}\n",
            p.id,
            u.address,
            u.width,
            u.pc,
            u.icount,
            u.class.name(),
            p.grade,
            p.source,
            p.evidence
        ));
    }
    if !r.run.writes.is_empty() {
        s.push_str(&format!("  + {} unknown write-only address(es), proposed as write rows\n", r.run.writes.len()));
    }
    let mut shown: std::collections::BTreeMap<&str, usize> = std::collections::BTreeMap::new();
    for c in &r.candidates {
        let n = shown.entry(c.hook).or_insert(0);
        *n += 1;
        if *n <= TEXT_PER_HOOK {
            let what = match part(r, c).as_str() {
                Some("start-up code") => "loop in the start-up code, not a main loop:".to_owned(),
                _ => format!("candidate {}", c.hook),
            };
            s.push_str(&format!("{what} {:#x} [{}] {}\n", c.address, c.grade, c.evidence));
        }
    }
    if r.candidates.len() > shown.values().map(|n| (*n).min(TEXT_PER_HOOK)).sum::<usize>() {
        s.push_str("(more candidates in the --out file)\n");
    }
    s
}
