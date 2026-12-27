//! One emulated machine of one flash image, driven by JSON lines on stdin: the second runner of the patch gate
//! (`firmware/recipes/compare.py`; the first is `emu serve`).
//!
//! `recipe_probe IMAGE [--board ID]`: one request object per line in, one `{"ok": value}` or `{"error": text}` per line out. It adds
//! two things to `emu serve`: calls of firmware functions, and a record of register writes. Memory reads and writes follow the same
//! rules (`emu_session::policy`: emulated RAM only). Register writes are recorded only for the ranges a request names, and a range
//! that touches a refused span (`data/boards/refused_spans.json`) is refused.
#![allow(
    clippy::too_many_lines,
    clippy::print_stdout,
    clippy::indexing_slicing,
    clippy::many_single_char_names,
    clippy::single_match_else,
    clippy::format_collect
)]

mod effects;
mod values;
mod writes;

use anyhow::{Result, anyhow, bail};
use emu_keys::{Cmd, Driver, Probe};
use emu_machine::events::{Schedule, check_lowered_schedule};
use emu_machine::{BOOT_LIMIT, EffectsConfig, Machine, Settings, attach_settings, embedded};
use emu_session::policy::{check_read, check_write};
use emu_source::{SourceFile, embedded_map, lower_events};
use serde_json::{Map, Value, json};
use std::collections::BTreeMap;
use std::io::{BufRead, Write};
use values::{hex, num, unhex};
use writes::Writes;

/// Instruction budget of one `call`.
const CALL_LIMIT: u64 = 50_000_000;
/// Ticks between two drains of the watch hits.
const SLICE: u32 = 250;

struct Runner {
    board: String,
    /// The image, for the seed boot of a saved-settings profile.
    flash: Vec<u8>,
    m: Machine,
    driver: Option<Driver>,
    booted: bool,
    slots: BTreeMap<String, Vec<u8>>,
    writes: Writes,
    effects: Option<EffectsConfig>,
}

impl Runner {
    fn address(&self, q: &Map<String, Value>) -> Result<u32> {
        if let Some(p) = q.get("deref") {
            let p = num(p)?;
            check_read(p, 4, self.m.xip()).map_err(|e| anyhow!("{e}"))?;
            let b = self.m.read_memory(p, 4)?;
            let base = u32::from_le_bytes([b[0], b[1], b[2], b[3]]);
            Ok(base.wrapping_add(q.get("offset").map(num).transpose()?.unwrap_or(0)))
        } else {
            num(q.get("addr").ok_or_else(|| anyhow!("addr or deref is required"))?)
        }
    }

    fn drive(&mut self, cmd: &Cmd) -> Result<()> {
        if self.driver.is_none() {
            self.driver = Some(Driver::start(&mut self.m, Probe::default(), 250)?);
        }
        let d = self.driver.as_mut().ok_or_else(|| anyhow!("no driver"))?;
        d.exec(&mut self.m, cmd, &mut |_| {})?;
        self.writes.drain(&mut self.m)
    }

    fn handle(&mut self, q: &Map<String, Value>) -> Result<Value> {
        let op = q.get("op").and_then(Value::as_str).ok_or_else(|| anyhow!("op is required"))?;
        if !matches!(op, "boot" | "watch_regs" | "effects_start") && !self.booted {
            bail!("boot first");
        }
        let text = |k: &str| q.get(k).and_then(Value::as_str).ok_or_else(|| anyhow!("{k} is required"));
        Ok(match op {
            "boot" => {
                if let Some(path) = q.get("settings") {
                    let path = path.as_str().ok_or_else(|| anyhow!("settings: a profile file"))?;
                    let settings = Settings::parse(&std::fs::read_to_string(path)?).map_err(|e| anyhow!("{e}"))?;
                    let seed = Machine::from_board(&self.flash, self.m.board().clone()).map_err(|e| anyhow!("{e}"))?;
                    attach_settings(&mut self.m, seed, &settings).map_err(|e| anyhow!("{e}"))?;
                }
                if let Some(c) = &self.effects {
                    self.m.start_effects(c)?;
                }
                match q.get("pc") {
                    Some(pc) => {
                        self.m.run_until(&[num(pc)?], BOOT_LIMIT)?;
                    }
                    None => {
                        let at = self.m.main_loop()?;
                        self.m.run_until(&[at], BOOT_LIMIT)?;
                    }
                }
                self.booted = true;
                self.writes.drain(&mut self.m)?;
                json!(true)
            }
            "run" => {
                let mut left = num(q.get("ticks").ok_or_else(|| anyhow!("ticks is required"))?)?;
                while left > 0 {
                    let n = left.min(SLICE);
                    self.drive(&Cmd::Wait(n))?;
                    left -= n;
                }
                json!(true)
            }
            "event" => {
                self.drive(&Cmd::Event(text("name")?.to_owned()))?;
                json!(true)
            }
            "source" => {
                let file = q.get("file").ok_or_else(|| anyhow!("file is required"))?;
                let file = SourceFile::parse(&file.to_string()).map_err(|e| anyhow!("{e}"))?;
                if file.board != self.board {
                    bail!("the source file is for {}", file.board);
                }
                let map =
                    embedded_map(&file.board).map_err(|e| anyhow!("{e}"))?.ok_or_else(|| anyhow!("no source map"))?;
                let lowered = lower_events(&file, &map).map_err(|e| anyhow!("{e}"))?;
                let b = self.m.board();
                let sched =
                    Schedule::parse(&lowered.events_json(&map.board), &b.id, &b.events).map_err(|e| anyhow!("{e}"))?;
                check_lowered_schedule(&b.id, &sched).map_err(|e| anyhow!("{e}"))?;
                self.m.attach_events(&sched).map_err(|e| anyhow!("{e}"))?;
                json!(sched.entries().len())
            }
            "call" => {
                let addr = num(q.get("addr").ok_or_else(|| anyhow!("addr is required"))?)?;
                let args: Vec<u32> = q
                    .get("args")
                    .and_then(Value::as_array)
                    .map_or(&[][..], Vec::as_slice)
                    .iter()
                    .map(num)
                    .collect::<Result<_>>()?;
                let pc = self.m.call(addr, &args, &[], CALL_LIMIT)?;
                if pc != Machine::CALL_RETURN {
                    bail!("call of {addr:#x} did not return (pc {pc:#x})");
                }
                let r3 = self.m.cpu.r[3];
                self.writes.drain(&mut self.m)?;
                json!(r3)
            }
            "read" => {
                let addr = self.address(q)?;
                let len = num(q.get("length").ok_or_else(|| anyhow!("length is required"))?)? as usize;
                check_read(addr, len, self.m.xip()).map_err(|e| anyhow!("{e}"))?;
                json!(hex(&self.m.read_memory(addr, len)?))
            }
            "write" => {
                let addr = self.address(q)?;
                let data = if q.contains_key("hex") {
                    unhex(text("hex")?)?
                } else {
                    check_read(addr, 1, self.m.xip()).map_err(|e| anyhow!("{e}"))?;
                    let set = q.get("set_bits").map(num).transpose()?.unwrap_or(0) as u8;
                    let clear = q.get("clear_bits").map(num).transpose()?.unwrap_or(0) as u8;
                    vec![(self.m.read_memory(addr, 1)?[0] | set) & !clear]
                };
                check_write(addr, data.len(), self.m.xip()).map_err(|e| anyhow!("{e}"))?;
                self.m.write_memory(addr, &data)?;
                json!(data.len())
            }
            "snapshot" => {
                self.slots.insert(text("name")?.to_owned(), self.m.snapshot());
                json!(true)
            }
            "restore" => {
                let s = self.slots.get(text("name")?).ok_or_else(|| anyhow!("no such snapshot"))?;
                // The key driver holds machine hooks and counts of the timeline left behind: make a new one.
                if let Some(d) = self.driver.take() {
                    d.close(&mut self.m);
                }
                self.m.restore(s)?;
                json!(true)
            }
            "effects_start" => {
                self.effects = Some(effects::config(q)?);
                json!(true)
            }
            "effects" => self.m.effects_json().ok_or_else(|| anyhow!("effects_start before boot first"))?,
            "watch_regs" => {
                let ranges = q.get("ranges").and_then(Value::as_array).ok_or_else(|| anyhow!("ranges is required"))?;
                self.writes.watch(&mut self.m, ranges)?
            }
            "regs_report" => self.writes.report(&mut self.m)?,
            other => bail!("unknown op {other:?}"),
        })
    }
}

fn main() -> Result<()> {
    let a: Vec<String> = std::env::args().collect();
    let image = a.get(1).ok_or_else(|| anyhow!("usage: recipe_probe IMAGE [--board ID]"))?;
    let board = a.iter().position(|x| x == "--board").and_then(|i| a.get(i + 1)).map_or("dell-up2718q", String::as_str);
    let flash = emu_core::dump::read(image)?;
    let m = Machine::from_board(&flash, embedded(board).map_err(|e| anyhow!("{e}"))?).map_err(|e| anyhow!("{e}"))?;
    let mut r = Runner {
        board: board.to_owned(),
        flash,
        m,
        driver: None,
        booted: false,
        slots: BTreeMap::new(),
        writes: Writes::default(),
        effects: None,
    };
    let out = std::io::stdout();
    for line in std::io::stdin().lock().lines() {
        let line = line?;
        if line.trim().is_empty() {
            continue;
        }
        let reply = match serde_json::from_str::<Map<String, Value>>(&line) {
            Ok(q) => match r.handle(&q) {
                Ok(v) => json!({"ok": v}),
                Err(e) => json!({"error": format!("{e:#}")}),
            },
            Err(e) => json!({"error": e.to_string()}),
        };
        let mut h = out.lock();
        writeln!(h, "{reply}")?;
        h.flush()?;
    }
    Ok(())
}
