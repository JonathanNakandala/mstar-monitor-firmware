//! Opt-in record of what a run did that a patch gate can compare: whether chosen address ranges were executed or
//! read, every register write, and what reached the EEPROM and the SPI flash. It installs no hook (so a hooked address can be
//! tracked and block boundaries stay as they are), but like every observer it puts the run on the observed path.
//!
//! Limits: loads made by hooks and by the DMA engine are not seen; a write inside a refused span
//! (`data/boards/refused_spans.json`) is not recorded at all; a restore does not roll the record back.

use crate::machine::Machine;
use crate::spi_nor::FlashModel;
use emu_core::{EmuError, EmuResult};
use emu_devices::eeprom::I2cEeprom;
use emu_devices::spi_nor::{FlashOp, Outcome};
use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write;

#[path = "effects_i2c.rs"]
mod i2c;
#[path = "effects_ml.rs"]
mod ml;

const REFUSED: &str = include_str!("../../../data/boards/refused_spans.json");
/// The banked scaler window: the first register selects the bank.
const XC_WINDOW: u32 = 0xA020_5E00;
const MMIO: std::ops::Range<u32> = 0xA000_0000..0xA100_0000;
/// Distinct values kept per register.
const MAX_VALUES: usize = 64;
/// The units EEPROM and flash contents are reported in, so that one byte that varies does not hide the rest.
const EEPROM_BLOCK: usize = 16;
const SECTOR: usize = 0x1000;
/// Most ranges and bytes tracked.
const MAX_RANGES: usize = 256;
const MAX_TRACKED: u64 = 1 << 20;

/// What to record.
#[derive(Clone, Debug, Default)]
pub struct EffectsConfig {
    /// Half-open address ranges whose execution and reads are counted.
    pub ranges: Vec<(u32, u32)>,
    /// Loads count only after an instruction in this range has run (keeps the loader's own reads of the image it
    /// unpacks out). `None`: from the start.
    pub reads_after: Option<(u32, u32)>,
    /// Attach an erased EEPROM (if the machine has none) and the SPI flash model, so both can be written.
    pub devices: bool,
    /// Instructions added to the tick period. A patch moves the firmware's code against the tick; a gate runs stock
    /// with this set to see which writes depend on that.
    pub tick_delta: i32,
}

#[derive(Default)]
struct Track {
    lo: u32,
    hi: u32,
    insns: u64,
    calls: u64,
    reads: u64,
    bytes: BTreeSet<u32>,
    reader: Option<u32>,
}

#[derive(Default)]
struct Reg {
    writes: u64,
    last: u32,
    values: BTreeSet<u32>,
    more: bool,
    seq: Sha256,
}

pub(crate) struct Effects {
    tracks: Vec<Track>,
    /// Lowest and highest tracked address: the cheap test of every instruction and load.
    span: (u32, u32),
    reads_after: Option<(u32, u32)>,
    armed: bool,
    refused: Vec<(u32, u32)>,
    bank: Option<u8>,
    regs: BTreeMap<(u32, Option<u8>), Reg>,
    flash: Option<FlashModel>,
    i2c: i2c::I2cLog,
    queues: ml::Queues,
}

/// The refused spans as half-open byte ranges of register space.
fn refused() -> EmuResult<Vec<(u32, u32)>> {
    let bad = || EmuError::InvalidArgument("refused_spans.json: no spans (unknown means protected)".into());
    let v: Value = serde_json::from_str(REFUSED).map_err(|_| bad())?;
    let spans = v.get("spans").and_then(Value::as_array).ok_or_else(bad)?;
    let byte = |h: u32| 0xA000_0000 + 2 * h - (h & 1);
    let number = |s: &Value, k: &str| {
        let text = s.get(k).and_then(Value::as_str)?;
        u32::from_str_radix(text.trim_start_matches("0x"), 16).ok()
    };
    let out: Option<Vec<(u32, u32)>> = spans
        .iter()
        .map(|s| Some((byte(number(s, "start")?) - 1, byte(number(s, "end")?.checked_sub(1)?) + 2)))
        .collect();
    out.filter(|o| !o.is_empty()).ok_or_else(bad)
}

/// The cached address of an access through the uncached DRAM alias.
fn unalias(addr: u32) -> u32 {
    if (0x8000_0000..0x9000_0000).contains(&addr) { addr - 0x8000_0000 } else { addr }
}

/// Per block that was written: its address -> how often and a digest of what it holds now.
fn per_block(written: &BTreeMap<usize, u64>, size: usize, content: &[u8]) -> Value {
    let block = |(&n, &writes): (&usize, &u64)| {
        let data = content.get(n * size..content.len().min((n + 1) * size)).unwrap_or_default();
        (format!("{:#08x}", n * size), json!({"writes": writes, "content": short(data)}))
    };
    Value::Object(written.iter().map(block).collect())
}

/// The first 8 bytes of a digest as hex.
fn hex8(digest: impl IntoIterator<Item = u8>) -> String {
    digest.into_iter().take(8).fold(String::new(), |mut out, b| {
        let _ = write!(out, "{b:02x}");
        out
    })
}

fn short(data: &[u8]) -> String {
    hex8(Sha256::digest(data))
}

impl Effects {
    pub(crate) fn insn(&mut self, pc: u32) {
        let pc = unalias(pc);
        if !self.armed
            && let Some((lo, hi)) = self.reads_after
            && (lo..hi).contains(&pc)
        {
            self.armed = true;
        }
        if pc < self.span.0 || pc >= self.span.1 {
            return;
        }
        for t in &mut self.tracks {
            if pc >= t.lo && pc < t.hi {
                t.insns += 1;
                t.calls += u64::from(pc == t.lo);
            }
        }
    }

    pub(crate) fn access(&mut self, write: bool, pc: u32, addr: u32, size: u32, value: u32) {
        if write { self.store(addr, size, value) } else { self.load(pc, addr, size) }
    }

    fn load(&mut self, pc: u32, addr: u32, size: u32) {
        let addr = unalias(addr);
        let end = addr.wrapping_add(size);
        if !self.armed || end <= self.span.0 || addr >= self.span.1 {
            return;
        }
        for t in &mut self.tracks {
            if addr < t.hi && end > t.lo {
                t.reads += 1;
                t.bytes.extend(addr.max(t.lo)..end.min(t.hi));
                t.reader.get_or_insert(pc);
            }
        }
    }

    fn store(&mut self, addr: u32, size: u32, value: u32) {
        if !MMIO.contains(&addr) {
            self.queues.store(unalias(addr), size, value);
            return;
        }
        if self.refused.iter().any(|&(s, e)| addr < e && addr + size > s) {
            return;
        }
        self.i2c.store(addr, size, value);
        let mut bank = None;
        if (XC_WINDOW..XC_WINDOW + 0x200).contains(&addr) {
            if addr == XC_WINDOW {
                self.bank = Some((value & 0xFF) as u8);
                return;
            }
            bank = self.bank;
        }
        self.regs.entry((addr, bank)).or_default().add(value, size);
    }
}

impl Machine {
    /// Starts the record. Call it before the boot to see boot-only code and boot-time writes.
    ///
    /// # Errors
    /// An empty or too large range list, or a flash model that cannot be attached.
    pub fn start_effects(&mut self, c: &EffectsConfig) -> EmuResult<()> {
        let total: u64 = c.ranges.iter().map(|&(l, h)| u64::from(h.saturating_sub(l))).sum();
        if c.ranges.len() > MAX_RANGES || total > MAX_TRACKED || c.ranges.iter().any(|&(l, h)| h <= l) {
            return Err(EmuError::InvalidArgument(format!(
                "effects: at most {MAX_RANGES} non-empty ranges of {MAX_TRACKED} bytes together"
            )));
        }
        let flash = if c.devices {
            if self.eeprom.is_none() {
                self.attach_eeprom(I2cEeprom::default());
            }
            Some(self.attach_spi_nor()?)
        } else {
            None
        };
        if c.tick_delta != 0 {
            let board = std::rc::Rc::make_mut(&mut self.board);
            let period = &mut board.interrupt.instructions_per_tick;
            *period = period.saturating_add_signed(i64::from(c.tick_delta)).max(1);
        }
        let span = c.ranges.iter().fold((u32::MAX, 0), |(a, b), &(l, h)| (a.min(l), b.max(h)));
        let tracks = c.ranges.iter().map(|&(lo, hi)| Track { lo, hi, ..Track::default() }).collect();
        self.set_effects(Some(Box::new(Effects {
            tracks,
            span,
            reads_after: c.reads_after,
            armed: c.reads_after.is_none(),
            refused: refused()?,
            bank: None,
            regs: BTreeMap::new(),
            flash,
            i2c: i2c::I2cLog::default(),
            queues: ml::Queues::default(),
        })));
        Ok(())
    }

    /// The record so far (`None` if it was not started). Data written to the EEPROM and the flash appears as digests.
    #[must_use]
    pub fn effects_json(&self) -> Option<Value> {
        let e = self.effects()?;
        let ranges: Vec<Value> = e
            .tracks
            .iter()
            .map(|t| {
                json!({"lo": t.lo, "hi": t.hi, "insns": t.insns, "calls": t.calls, "reads": t.reads,
                    "bytes_read": t.bytes.len(), "reader": t.reader})
            })
            .collect();
        let mmio: Map<String, Value> = e
            .regs
            .iter()
            .map(|((a, bank), r)| {
                let key = bank.map_or_else(|| format!("{a:#010x}"), |b| format!("{a:#010x}@{b:02x}"));
                (key, r.json())
            })
            .collect();
        let queues: Map<String, Value> = e.queues.records.iter().map(|(k, r)| (k.clone(), r.json())).collect();
        let eeprom = self.eeprom.as_ref().map(|p| {
            let port = p.borrow();
            let rom = port.slave();
            let mut blocks: BTreeMap<usize, u64> = BTreeMap::new();
            for (at, data) in &rom.writes {
                let last = (*at as usize + data.len().max(1) - 1) / EEPROM_BLOCK;
                for block in *at as usize / EEPROM_BLOCK..=last {
                    *blocks.entry(block).or_default() += 1;
                }
            }
            per_block(&blocks, EEPROM_BLOCK, rom.data())
        });
        let flash = e.flash.as_ref().map(|f| {
            let log = f.log();
            let ops: Vec<Value> = log
                .iter()
                .map(|v| json!([format!("{:?}", v.op), v.address, v.length, format!("{:?}", v.outcome)]))
                .collect();
            // Content of the sectors that were changed, as the machine's flash now holds them.
            let mut sectors: BTreeMap<usize, u64> = BTreeMap::new();
            for v in log.iter().filter(|v| v.outcome == Outcome::Applied && v.op != FlashOp::WriteStatus) {
                let last = (v.address as usize + (v.length as usize).max(1) - 1) / SECTOR;
                for sector in v.address as usize / SECTOR..=last {
                    *sectors.entry(sector).or_default() += 1;
                }
            }
            let image = self.map.shared_flash().image();
            json!({"ops": ops, "sectors": per_block(&sectors, SECTOR, &image), "status": f.status()})
        });
        Some(
            json!({"ranges": ranges, "mmio": mmio, "eeprom": eeprom, "flash": flash, "i2c": e.i2c.json(), "queues": queues, "reads_armed": e.armed}),
        )
    }
}

#[cfg(test)]
#[path = "effects_tests.rs"]
mod tests;
