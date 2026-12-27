//! The refused-span check of signal rows (finding 5; earlier work extends it to the rows the source lowering emits).
//!
//! `emu.events/1` entry `rows` attach input-signal bytes the emulated firmware then reads. `write_mem` and `mem` refuse register
//! space whole; the rows used to accept any address from 0xA0000000. A schedule that a request supplies (`emu serve` `events`) is
//! now checked with [`check_schedule`] against the same refusal list as the committed register tables
//! (`data/boards/refused_spans.json`: the HDCP mailbox and engine banks and the Secure R2 doorbells): a row inside a span
//! is refused unless
//! the address is on the reviewed list (`data/boards/refused_spans_reviewed.json`, the rows that were already committed, such
//! as the HDMI lock rows) and only the rows reviewed in the board's own sidecar tables (the files named after the board id; the Dell base table, which
//! mirrors what the stock firmware reads and holds the mailbox rows, is not an exception). The reviewed list is the exception list; both files are read at build time.

use emu_core::{EmuError, EmuResult};
use serde_json::Value;
use std::collections::BTreeSet;
use std::sync::OnceLock;

const SPANS: &str = include_str!("../../../../data/boards/refused_spans.json");
/// The reason category of the rows only the source lowering (the emulator's own source model) emits.
pub const SOURCE_LOWERED: &str = "source-lowered-latch";

const REVIEWED: &str = include_str!("../../../../data/boards/refused_spans_reviewed.json");

struct Lists {
    /// Handle ranges `(start, end, role)`, end exclusive.
    spans: Vec<(u32, u32, String)>,
    /// `(file name, rows a request may name, rows the source lowering may emit)` as in the list.
    reviewed: Vec<(String, BTreeSet<u32>, BTreeSet<u32>)>,
}

fn hex(v: &Value) -> Option<u32> {
    u32::from_str_radix(v.as_str()?.trim_start_matches("0x"), 16).ok()
}

/// The addresses of one file of the reviewed list: an array of addresses (`/1`), or an object address -> reason (`/2`). Rows whose
/// reason names the HDCP mailbox or the Secure R2 registers are never exceptions, whatever the file says. The reason
/// [`SOURCE_LOWERED`] is an exception for the rows the source lowering emits, never for a row a request names.
fn rows_of_file(v: &Value, lowered: bool) -> BTreeSet<u32> {
    match v {
        Value::Array(a) => a.iter().filter_map(hex).collect(),
        Value::Object(o) => o
            .iter()
            .filter(|(_, why)| {
                let why = why.as_str().unwrap_or_default();
                !(why.starts_with("mailbox") || why.contains("secure-r2") || (!lowered && why == SOURCE_LOWERED))
            })
            .filter_map(|(k, _)| hex(&Value::from(k.as_str())))
            .collect(),
        _ => BTreeSet::new(),
    }
}

fn lists() -> &'static Lists {
    static LISTS: OnceLock<Lists> = OnceLock::new();
    LISTS.get_or_init(|| {
        let spans: Value = serde_json::from_str(SPANS).unwrap_or_default();
        let reviewed: Value = serde_json::from_str(REVIEWED).unwrap_or_default();
        let spans = spans
            .get("spans")
            .and_then(Value::as_array)
            .map(|a| {
                a.iter()
                    .filter_map(|s| {
                        Some((hex(s.get("start")?)?, hex(s.get("end")?)?, s.get("role")?.as_str()?.to_owned()))
                    })
                    .collect()
            })
            .unwrap_or_default();
        let reviewed = reviewed
            .get("reviewed")
            .and_then(Value::as_object)
            .map(|o| o.iter().map(|(f, v)| (f.clone(), rows_of_file(v, false), rows_of_file(v, true))).collect())
            .unwrap_or_default();
        Lists { spans, reviewed }
    })
}

/// The refusal list is read at build time and must parse: a missing or damaged file would otherwise refuse nothing.
fn loaded() -> EmuResult<&'static Lists> {
    let l = lists();
    if l.spans.is_empty() {
        return Err(EmuError::InvalidArgument("refused_spans.json: no spans (unknown means protected)".into()));
    }
    Ok(l)
}

/// Checks every row of a schedule: the request-supplied form of `rows`. The rows the source lowering computes from a signal state
/// (`emu run --source`, the `source` op) go through [`check_lowered_schedule`], whose exception list is wider.
///
/// # Errors
/// `InvalidArgument` naming the entry, the address and the span of the first row refused.
pub fn check_schedule(board: &str, schedule: &super::Schedule) -> EmuResult<()> {
    check_entries(board, schedule, false)
}

/// Checks every row of a schedule the source lowering produced: the same refused spans, with the reviewed list as the
/// exception including its `source-lowered-latch` rows (emulator latches written by the emulator's own source model).
///
/// # Errors
/// `InvalidArgument` naming the entry, the address and the span of the first row refused.
pub fn check_lowered_schedule(board: &str, schedule: &super::Schedule) -> EmuResult<()> {
    check_entries(board, schedule, true)
}

fn check_entries(board: &str, schedule: &super::Schedule, lowered: bool) -> EmuResult<()> {
    for (i, e) in schedule.entries().iter().enumerate() {
        for (addr, _) in e.rows.iter().flatten() {
            check(board, *addr, lowered)
                .map_err(|err| EmuError::InvalidArgument(format!("events file: entry {i}: rows: {err}")))?;
        }
    }
    Ok(())
}

/// The RIU handle of an application byte address (the inverse of `0xA0000000 + 2h - (h & 1)`).
fn handle(addr: u32) -> u32 {
    (addr.wrapping_sub(0xA000_0000) >> 1) + (addr & 1)
}

/// Refuses a row address that is not register space the rows may name: below 0xA0000000 or past the 16 MiB register window,
/// or inside a refused span and not on the reviewed list.
///
/// `board` is the machine's board id: only the reviewed rows of its own register tables count.
///
/// # Errors
/// `InvalidArgument` naming the address and the span.
pub fn check_row(board: &str, addr: u32) -> EmuResult<()> {
    check(board, addr, false)
}

/// [`check_row`] for a row the source lowering emits: also accepts the reviewed `source-lowered-latch` rows.
///
/// # Errors
/// `InvalidArgument` naming the address and the span.
pub fn check_lowered_row(board: &str, addr: u32) -> EmuResult<()> {
    check(board, addr, true)
}

fn check(board: &str, addr: u32, lowered: bool) -> EmuResult<()> {
    let l = loaded()?;
    if !(0xA000_0000..0xA100_0000).contains(&addr) {
        return Err(EmuError::InvalidArgument(format!(
            "signal row {addr:#x}: outside the register window 0xa0000000..0xa1000000"
        )));
    }
    let h = handle(addr);
    let own = |f: &str| {
        let name = f.rsplit('/').next().unwrap_or(f);
        name.strip_prefix(board).is_some_and(|rest| rest.starts_with('.'))
    };
    let reviewed = l.reviewed.iter().any(|(f, req, low)| own(f) && if lowered { low } else { req }.contains(&addr));
    if let Some((_, _, role)) = l.spans.iter().find(|(lo, hi, _)| (*lo..*hi).contains(&h))
        && !reviewed
    {
        return Err(EmuError::InvalidArgument(format!(
            "signal row {addr:#x}: inside the refused span {role} (HDCP and Secure R2 registers are protected; only the reviewed rows of data/boards/refused_spans_reviewed.json are allowed)"
        )));
    }
    Ok(())
}
