//! The overlay register file (`emu.discover.overlay/1`): accepted proposals, kept apart from every shipped table. A run
//! reads it on top of the board's own table; nothing here rewrites another file.

use crate::model::{Model, Proposal};
use emu_bus::{Kind, StrictTable};
use emu_core::{EmuError, EmuResult};
use emu_machine::{Board, Device};
use serde_json::{Value, json};
use std::path::Path;

/// The schema name.
pub const SCHEMA: &str = "emu.discover.overlay/1";

/// One accepted row.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Row {
    /// The proposal id it came from.
    pub id: String,
    /// Register address.
    pub address: u32,
    /// `r`, `w` or `rw`.
    pub access: String,
    /// Phase text.
    pub phase: String,
    /// `latch`, `fixed` or `self-clear`.
    pub model: String,
    /// The value (`fixed`) or mask (`self-clear`); 0 for the latch.
    pub arg: u32,
    /// Grade of the proposal.
    pub grade: char,
    /// The proposal's evidence.
    pub evidence: String,
}

/// What a run that applied rows reached.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct History {
    /// Instructions the run executed.
    pub instructions: u64,
    /// How it ended.
    pub end: String,
    /// Rows applied after it (empty for a round that only stalled).
    pub applied: Vec<String>,
    /// The poll limit the run used (0 in a file written before it was recorded; D9).
    pub poll_stop: u64,
}

/// The overlay.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Overlay {
    /// Accepted rows, ascending by address.
    pub rows: Vec<Row>,
    /// One entry per round that applied something or stalled on a poll (D9).
    pub history: Vec<History>,
}

impl Overlay {
    /// Adds the proposal as a row unless the address already has one; true if added. A closed register is never added.
    pub fn add(&mut self, p: &Proposal) -> bool {
        if p.closed {
            return false;
        }
        let (model, arg) = match p.model {
            Model::Latch => ("latch", 0),
            Model::Fixed(v) => ("fixed", v),
            Model::SelfClear(m) => ("self-clear", m),
        };
        if let Some(old) = self.rows.iter_mut().find(|r| r.address == p.address) {
            // An existing row grows: a read access it lacks (the write was seen first), or a model derived for a poll that
            // stalled the run where the row only had the latch default.
            let wants_read = p.access.contains('r') && !old.access.contains('r');
            let upgrade = old.model == "latch" && model != "latch";
            if !wants_read && !upgrade {
                return false;
            }
            if upgrade {
                (old.model, old.arg, old.grade, old.evidence) = (model.to_owned(), arg, p.grade, p.evidence.clone());
            }
            let w = old.access.contains('w') || p.access.contains('w');
            let r = old.access.contains('r') || p.access.contains('r');
            old.access = format!("{}{}", if r { "r" } else { "" }, if w { "w" } else { "" });
            return true;
        }
        let row = Row {
            id: p.id.clone(),
            address: p.address,
            access: p.access.to_owned(),
            phase: p.phase.clone(),
            model: model.to_owned(),
            arg,
            grade: p.grade,
            evidence: p.evidence.clone(),
        };
        let at = self.rows.partition_point(|r| r.address < p.address);
        self.rows.insert(at, row);
        true
    }

    /// Adds the rows to the table and the models to the board (never to a file).
    pub fn apply(&self, table: &mut StrictTable, board: &mut Board) {
        for r in &self.rows {
            for (c, kind) in [('r', Kind::Read), ('w', Kind::Write)] {
                if r.access.contains(c) {
                    table.learn(r.address, kind, &r.phase);
                }
            }
            match r.model.as_str() {
                "fixed" => board.fixed_reads.push((r.address, r.arg)),
                "self-clear" => board.devices.push(Device {
                    id: format!("discover-{:08x}", r.address),
                    kind: "boot-stub".to_owned(),
                    present: Some(true),
                    model: format!("self-clear:{:#x}:{:#x}", r.address, r.arg),
                    ..Device::default()
                }),
                _ => {}
            }
        }
    }

    /// The rows in the `registers.json` format (one entry per line), for a tool that takes `--registers`.
    #[must_use]
    pub fn registers_text(&self) -> String {
        let lines: Vec<String> = self
            .rows
            .iter()
            .map(|r| {
                format!(
                    "  \"{:#010x}\": {{\"access\":\"{}\",\"phase\":\"{}\",\"assumed_zero\":{}}}",
                    r.address,
                    r.access,
                    r.phase,
                    r.access.contains('r')
                )
            })
            .collect();
        format!("{{\n{}\n}}\n", lines.join(",\n"))
    }

    /// The JSON value.
    #[must_use]
    pub fn to_json(&self) -> Value {
        let rows: Vec<Value> = self.rows.iter().map(|r| json!({"id": r.id, "address": format!("{:#010x}", r.address), "access": r.access, "phase": r.phase, "model": {"kind": r.model, "value": format!("{:#x}", r.arg)}, "grade": r.grade.to_string(), "status": "applied", "evidence": r.evidence})).collect();
        let hist: Vec<Value> = self
            .history
            .iter()
            .map(|h| json!({"instructions": h.instructions, "end": h.end, "applied": h.applied, "poll_stop": h.poll_stop}))
            .collect();
        json!({"schema": SCHEMA, "rows": rows, "history": hist})
    }

    /// Reads a file; a missing file is an empty overlay.
    ///
    /// # Errors
    /// `InvalidArgument` if the file exists but is not an overlay.
    pub fn load(path: &Path) -> EmuResult<Self> {
        let Ok(text) = std::fs::read_to_string(path) else { return Ok(Self::default()) };
        let bad = |m: &str| EmuError::InvalidArgument(format!("{}: {m}", path.display()));
        let v: Value = serde_json::from_str(&text).map_err(|e| bad(&e.to_string()))?;
        if v["schema"] != SCHEMA {
            return Err(bad("not an emu.discover.overlay/1 file"));
        }
        let num = |x: &Value| x.as_str().and_then(|s| u32::from_str_radix(s.trim_start_matches("0x"), 16).ok());
        let mut o = Self::default();
        for r in v["rows"].as_array().map_or(&[][..], Vec::as_slice) {
            let s = |k: &str| r[k].as_str().unwrap_or_default().to_owned();
            o.rows.push(Row {
                id: s("id"),
                address: num(&r["address"]).ok_or_else(|| bad("bad address"))?,
                access: s("access"),
                phase: s("phase"),
                model: r["model"]["kind"].as_str().unwrap_or("latch").to_owned(),
                arg: num(&r["model"]["value"]).unwrap_or(0),
                grade: s("grade").chars().next().unwrap_or('U'),
                evidence: s("evidence"),
            });
        }
        for h in v["history"].as_array().map_or(&[][..], Vec::as_slice) {
            o.history.push(History {
                instructions: h["instructions"].as_u64().unwrap_or(0),
                end: h["end"].as_str().unwrap_or_default().to_owned(),
                poll_stop: h["poll_stop"].as_u64().unwrap_or(0),
                applied: h["applied"]
                    .as_array()
                    .map_or_else(Vec::new, |a| a.iter().filter_map(|x| x.as_str().map(str::to_owned)).collect()),
            });
        }
        Ok(o)
    }

    /// Writes the file.
    ///
    /// # Errors
    /// `InvalidArgument` if it cannot be written.
    pub fn save(&self, path: &Path) -> EmuResult<()> {
        let text =
            serde_json::to_string_pretty(&self.to_json()).map_err(|e| EmuError::InvalidArgument(e.to_string()))?;
        std::fs::write(path, text + "\n").map_err(|e| EmuError::InvalidArgument(format!("{}: {e}", path.display())))
    }
}
