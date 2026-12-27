//! Read or write: the classification of a DDC/CI message from the repository's own DDC data
//! (`mstarfw/src/mstarfw/data/ddc/{risk,subcommands}.json`, read here with `include_str!`; this
//! crate has no I/O). Nothing is assumed: an opcode or sub-command the data does not call a read is a write, and a
//! board without a family in the data (Samsung, Dough, ...) accepts only the standard read opcodes.
//!
//! Rules: a standard opcode is what `risk.json` `opcodes` says (Get VCP `0x01`, timing report `0x07`, capabilities `0xF3` are
//! reads; `0xF5` and `0xB1` return a fixed code and do nothing). For `0xCC`, `0xF0` and `0xF1` the sub-command (second byte)
//! is looked up in `subcommands.json` for the board's family. Dell: `0xCC` is never a read (every row of `dell_cc` writes,
//! hangs or is unverified); `0xF0` and `0xF1` follow the row's `opcode_gate` and `safety`; an `F0 first` row sent as `F1`
//! is an inferred read that was not retraced (`F1 04` resets colour and saves), so it counts as a write. `MStar` KTC, GP27U
//! and LG: `F0` and `F1` return 0 at once (no effect), `0xCC` reads are the `read-only` rows of the three tiers. The
//! special sub-commands (`A7`, `A8`, `F2`, `F4`, `F6`, `F7`, `FA`, `FB`) are always writes.

use serde_json::Value;

const RISK: &str = include_str!("../../../../mstarfw/src/mstarfw/data/ddc/risk.json");
const SUBS: &str = include_str!("../../../../mstarfw/src/mstarfw/data/ddc/subcommands.json");

/// What a message does.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DdcKind {
    /// Reads and replies.
    Read,
    /// The firmware returns a fixed code or 0: nothing happens.
    NoEffect,
    /// Writes, can write, hangs, or is not known to be a read.
    Write,
}

/// A classification with its reason (for error text).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DdcClass {
    /// The kind.
    pub kind: DdcKind,
    /// Why, in one line.
    pub why: String,
}

impl DdcClass {
    /// True for a message that can run without `allow_writes`.
    #[must_use]
    pub fn is_safe(&self) -> bool {
        self.kind != DdcKind::Write
    }
}

fn class(kind: DdcKind, why: impl Into<String>) -> DdcClass {
    DdcClass { kind, why: why.into() }
}

fn write(why: impl Into<String>) -> DdcClass {
    class(DdcKind::Write, why)
}

/// The family of the data a board id belongs to.
#[must_use]
pub fn family_of(board: &str) -> Option<&'static str> {
    match board {
        b if b.starts_with("dell-") => Some("dell"),
        "ktc-m27p20p" => Some("ktc"),
        "cooler-master-gp27u" => Some("gp27u"),
        "lg-28mq780" => Some("lg"),
        _ => None,
    }
}

fn rows(family: &str, sub: u8) -> Vec<Value> {
    let Ok(v) = serde_json::from_str::<Value>(SUBS) else { return Vec::new() };
    let key = format!("{sub:02x}");
    let list = v.get("rows").and_then(Value::as_array).cloned().unwrap_or_default();
    list.into_iter()
        .filter(|r| r.get("family").and_then(Value::as_str) == Some(family))
        .filter(|r| r.get("sub").and_then(Value::as_str) == Some(key.as_str()))
        .collect()
}

fn safety(row: &Value) -> &str {
    row.get("safety").and_then(Value::as_str).unwrap_or("unclassified")
}

fn dell_dispatch(op: u8, sub: u8) -> DdcClass {
    let found = rows("dell", sub);
    let Some(row) = found.first().filter(|_| found.len() == 1) else {
        return write(format!("Dell sub-command {sub:#04x} is not in the dispatch table of the data"));
    };
    let gate = row.get("opcode_gate").and_then(Value::as_str).unwrap_or("");
    let read = safety(row) == "read-only";
    let by_safety = || {
        if read {
            class(DdcKind::Read, format!("Dell sub {sub:#04x} is read-only by code reading"))
        } else {
            write(format!("Dell sub {sub:#04x} is {}", safety(row)))
        }
    };
    let (f0, f1) = (gate.starts_with("F0"), gate.starts_with("F1 only"));
    if gate.starts_with("none") || (op == 0xF0 && f0) || (op == 0xF1 && f1) {
        by_safety()
    } else if op == 0xF1 && f0 {
        write(format!(
            "Dell sub {sub:#04x} is gated F0 first: the F1 read was not retraced and some F1 subs run the F0 body"
        ))
    } else if (op == 0xF0 && f1) || (op == 0xF1 && gate.starts_with("F0 only")) {
        class(DdcKind::NoEffect, format!("Dell sub {sub:#04x}: this opcode returns 0 at once (gate {gate:?})"))
    } else {
        write(format!("Dell sub {sub:#04x}: opcode gating not recorded"))
    }
}

fn mstar(family: &str, op: u8, sub: u8) -> DdcClass {
    if op != 0xCC {
        let listed = serde_json::from_str::<Value>(RISK)
            .ok()
            .and_then(|v| v.pointer("/mstar_gate/f0f1_families_emulator").cloned())
            .and_then(|l| l.as_array().cloned())
            .is_some_and(|l| l.iter().any(|f| f.as_str() == Some(family)));
        return if listed {
            class(DdcKind::NoEffect, "the MStar vendor router returns 0 at once for F0 and F1")
        } else {
            write(format!("F0 and F1 are not confirmed no-ops on family {family}"))
        };
    }
    let found = rows(family, sub);
    match found.as_slice() {
        [row] if safety(row) == "read-only" => class(DdcKind::Read, format!("CC {sub:#04x} is read-only")),
        [row] => write(format!("CC {sub:#04x} is {}", safety(row))),
        _ => write(format!("CC {sub:#04x} is not (uniquely) in the {family} tables")),
    }
}

/// Classifies a DDC/CI message (`payload[0]` is the opcode) for a board.
#[must_use]
pub fn classify(board: &str, payload: &[u8]) -> DdcClass {
    let Some(&op) = payload.first() else { return write("empty message") };
    let risk: Value = serde_json::from_str(RISK).unwrap_or(Value::Null);
    if let Some(e) = risk.pointer(&format!("/opcodes/{op:02x}/all")) {
        let text = e.get("text").and_then(Value::as_str).unwrap_or("");
        return match e.get("cls").and_then(Value::as_str) {
            Some("read") => class(DdcKind::Read, text),
            Some("no-effect") => class(DdcKind::NoEffect, text),
            _ => write(text),
        };
    }
    if !matches!(op, 0xCC | 0xF0 | 0xF1) {
        return write(format!("opcode {op:#04x} is not in the classification data"));
    }
    let Some(&sub) = payload.get(1) else { return write(format!("opcode {op:#04x} without a sub-command")) };
    if risk.pointer(&format!("/special_subs/{sub:02x}")).is_some() {
        return write(format!("sub-command {sub:#04x} is a register, staging, flash or reset command"));
    }
    match (family_of(board), op) {
        (Some("dell"), 0xCC) => write(format!("Dell CC {sub:#04x}: no CC sub-command is a read (dell_cc table)")),
        (Some("dell"), _) => dell_dispatch(op, sub),
        (Some(f), _) => mstar(f, op, sub),
        (None, _) => write(format!("board {board:?} has no DDC classification in the data")),
    }
}
