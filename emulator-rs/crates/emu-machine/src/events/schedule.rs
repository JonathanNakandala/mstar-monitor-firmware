//! The schedule file of `emu.events/1`: a time-ordered list of named events, checked against the board's `events` group.
//!
//! An example is in `emulator-rs/docs/events.md`.
//!
//! `ticks` count the application's virtual time (the tick word) and `insns` count instructions, both from the moment the
//! schedule is attached; a tick event is applied at the tick boundary (after the handler), an instruction event at the
//! first block boundary at or after its count. Entries are stably sorted by time per clock (ties keep file order).

use crate::board::{Effect, Events};
use emu_core::{EmuError, EmuResult};
use serde_json::{Map, Value, json};

/// Schema name of a schedule file.
pub const SCHEDULE_SCHEMA: &str = "emu.events/1";

/// Which counter an entry waits on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Clock {
    /// Virtual ticks (the application's tick word).
    Ticks,
    /// Executed instructions.
    Insns,
}

impl Clock {
    /// The word used in files and reports.
    #[must_use]
    pub const fn word(self) -> &'static str {
        match self {
            Self::Ticks => "ticks",
            Self::Insns => "insns",
        }
    }
}

/// One scheduled event.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Entry {
    /// Counter.
    pub clock: Clock,
    /// Count since the attach.
    pub at: u64,
    /// Event name (a key of the board's `events`).
    pub event: String,
    /// For an event with a `ddc` effect: the DDC data to deliver instead of the profile's (the entry key `payload`).
    pub payload: Option<Vec<u8>>,
    /// For an event with a `signal` attach effect: `(RIU byte address, value)` rows to attach instead of the profile's
    /// fixed set (the entry key `rows`). Part of the schedule, so it is in the snapshot's signal rows when applied.
    pub rows: Option<Vec<(u32, u8)>>,
}

/// A checked schedule.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Schedule {
    pub(crate) entries: Vec<Entry>,
}

fn bad(msg: impl std::fmt::Display) -> EmuError {
    EmuError::InvalidArgument(format!("events file: {msg}"))
}

fn keys(o: &Map<String, Value>, path: &str, allowed: &[&str]) -> EmuResult<()> {
    match o.keys().find(|k| !allowed.contains(&k.as_str()) && *k != "notes") {
        Some(k) => Err(bad(format!("{path}: unknown key {k:?} (allowed: {})", allowed.join(", ")))),
        None => Ok(()),
    }
}

fn entry(v: &Value, path: &str, board: &str, known: &Events) -> EmuResult<Entry> {
    let o = v.as_object().ok_or_else(|| bad(format!("{path}: expected an object")))?;
    keys(o, path, &["at", "event", "payload", "rows"])?;
    let at = o.get("at").and_then(Value::as_object).ok_or_else(|| bad(format!("{path}.at: expected an object")))?;
    keys(at, &format!("{path}.at"), &["ticks", "insns"])?;
    let (clock, count) = match (at.get("ticks"), at.get("insns")) {
        (Some(t), None) => (Clock::Ticks, t),
        (None, Some(i)) => (Clock::Insns, i),
        _ => return Err(bad(format!("{path}.at: exactly one of \"ticks\" or \"insns\""))),
    };
    let at =
        count.as_u64().ok_or_else(|| bad(format!("{path}.at.{}: expected a non-negative integer", clock.word())))?;
    let name = o
        .get("event")
        .and_then(Value::as_str)
        .ok_or_else(|| bad(format!("{path}.event: expected an event name (a string)")))?;
    if !known.events.contains_key(name) {
        let list = if known.events.is_empty() { "none".to_owned() } else { known.names().join(", ") };
        return Err(bad(format!("{path}.event: board {board} has no event {name:?}; its events: {list}")));
    }
    let payload = o.get("payload").map(|p| payload_of(p, path, known, name)).transpose()?;
    let rows = o.get("rows").map(|r| rows_of(r, path, known, name)).transpose()?;
    Ok(Entry { clock, at, event: name.to_owned(), payload, rows })
}

/// The `rows` of an entry: `[address, value]` pairs, only for an event with a `signal` attach effect.
fn rows_of(v: &Value, path: &str, known: &Events, name: &str) -> EmuResult<Vec<(u32, u8)>> {
    let attaches = known
        .events
        .get(name)
        .is_some_and(|d| d.effects.iter().any(|c| matches!(c.effect, Effect::Signal { attach: true, .. })));
    if !attaches {
        return Err(bad(format!("{path}.rows: event {name:?} has no signal attach effect to take rows")));
    }
    let list = v.as_array().ok_or_else(|| bad(format!("{path}.rows: expected an array of [address, value]")))?;
    if list.is_empty() || list.len() > 4096 {
        return Err(bad(format!("{path}.rows: 1 to 4096 rows")));
    }
    let mut out = Vec::new();
    for (i, r) in list.iter().enumerate() {
        let pair = r.as_array().filter(|p| p.len() == 2);
        let at =
            pair.and_then(|p| p.first()?.as_u64()).and_then(|a| u32::try_from(a).ok()).filter(|a| *a >= 0xA000_0000);
        let value = pair.and_then(|p| p.get(1)?.as_u64()).and_then(|b| u8::try_from(b).ok());
        match (at, value) {
            (Some(a), Some(b)) => out.push((a, b)),
            _ => return Err(bad(format!("{path}.rows[{i}]: [register address (0xA0000000 or above), byte 0 to 255]"))),
        }
    }
    Ok(out)
}

/// The `payload` of an entry: byte numbers, only for an event that has a `ddc` effect or a width-1 `sequence` effect (the
/// payload then replaces the sequence's values).
fn payload_of(v: &Value, path: &str, known: &Events, name: &str) -> EmuResult<Vec<u8>> {
    let has_ddc = known.events.get(name).is_some_and(|d| d.effects.iter().any(|c| matches!(c.effect, Effect::Ddc(_))));
    let has_seq = known
        .events
        .get(name)
        .is_some_and(|d| d.effects.iter().any(|c| matches!(c.effect, Effect::Sequence { width: 1, .. })));
    if !has_ddc && !has_seq {
        return Err(bad(format!(
            "{path}.payload: event {name:?} has no ddc effect to take a payload (nor a width-1 sequence effect)"
        )));
    }
    let max = if has_ddc { emu_devices::ddc::MAX_PAYLOAD } else { 256 };
    let list = v.as_array().ok_or_else(|| bad(format!("{path}.payload: expected an array of bytes")))?;
    let mut out = Vec::new();
    for (i, b) in list.iter().enumerate() {
        let n = b.as_u64().and_then(|n| u8::try_from(n).ok());
        out.push(n.ok_or_else(|| bad(format!("{path}.payload[{i}]: a byte (0 to 255)")))?);
    }
    if out.is_empty() || out.len() > max {
        return Err(bad(format!("{path}.payload: 1 to {max} bytes")));
    }
    Ok(out)
}

impl Schedule {
    /// Parses and checks a schedule file against the events of `board_id`.
    ///
    /// # Errors
    /// `InvalidArgument` naming the path of the field: bad JSON, wrong schema, a `board` that is not `board_id`, an
    /// unknown key, an event the board does not define, a time that is not a non-negative integer.
    pub fn parse(text: &str, board_id: &str, known: &Events) -> EmuResult<Self> {
        let v: Value = serde_json::from_str(text).map_err(|e| bad(e.to_string()))?;
        let top = v.as_object().ok_or_else(|| bad("$: expected an object"))?;
        keys(top, "$", &["schema", "board", "events"])?;
        if top.get("schema").and_then(Value::as_str) != Some(SCHEDULE_SCHEMA) {
            return Err(bad(format!("$.schema: expected {SCHEDULE_SCHEMA:?}")));
        }
        if let Some(b) = top.get("board").and_then(Value::as_str).filter(|b| *b != board_id) {
            return Err(bad(format!("$.board: the file is for {b:?}, the machine is {board_id:?}")));
        }
        let list = top.get("events").and_then(Value::as_array).ok_or_else(|| bad("$.events: expected an array"))?;
        let mut entries = Vec::new();
        for (i, e) in list.iter().enumerate() {
            entries.push(entry(e, &format!("$.events[{i}]"), board_id, known)?);
        }
        Ok(Self::new(entries))
    }

    /// The `emu.events/1` document of this schedule (without `board`), which [`Schedule::parse`] reads back.
    #[must_use]
    pub fn to_json(&self) -> String {
        let events: Vec<Value> = self
            .entries
            .iter()
            .map(|e| {
                let mut o = Map::new();
                o.insert("at".into(), json!({e.clock.word(): e.at}));
                o.insert("event".into(), json!(e.event));
                if let Some(p) = &e.payload {
                    o.insert("payload".into(), json!(p));
                }
                if let Some(r) = &e.rows {
                    o.insert("rows".into(), json!(r));
                }
                Value::Object(o)
            })
            .collect();
        json!({"schema": SCHEDULE_SCHEMA, "events": events}).to_string()
    }

    /// A schedule from entries (stably sorted by clock then time).
    #[must_use]
    pub fn new(mut entries: Vec<Entry>) -> Self {
        entries.sort_by_key(|e| (e.clock == Clock::Insns, e.at));
        Self { entries }
    }

    /// The entries in firing order per clock.
    #[must_use]
    pub fn entries(&self) -> &[Entry] {
        &self.entries
    }
}
