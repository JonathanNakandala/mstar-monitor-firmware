//! The record of register writes: per address (and, in the scaler window, per bank) the count, the last value and a digest.

use crate::values::{hex, num};
use anyhow::{Result, anyhow, bail};
use emu_machine::{Machine, WATCH_WRITE, WatchAction, statefile};
use serde_json::{Map, Value, json};
use std::collections::BTreeMap;

const REFUSED: &str = include_str!("../../../../data/boards/refused_spans.json");
const HIT_CAP: usize = 4_000_000;
/// The banked scaler window: 256 16-bit registers, the first one selects the bank.
const XC_WINDOW: u32 = 0xA020_5E00;

/// The refused spans as byte ranges of register space.
fn refused() -> Result<Vec<(u64, u64)>> {
    let v: Value = serde_json::from_str(REFUSED)?;
    let byte = |h: u64| 0xA000_0000 + 2 * h - (h & 1);
    v["spans"]
        .as_array()
        .ok_or_else(|| anyhow!("refused_spans.json: no spans"))?
        .iter()
        .map(|s| {
            let (start, end) = (u64::from(num(&s["start"])?), u64::from(num(&s["end"])?));
            // end is exclusive: the last index is end - 1
            Ok((byte(start) - 1, byte(end - 1) + 2))
        })
        .collect()
}

#[derive(Default)]
struct Written {
    count: u64,
    last: u32,
    seq: Vec<u8>,
    first: Vec<u32>,
}

#[derive(Default)]
pub(crate) struct Writes {
    /// The scaler window's selected bank, from the last recorded write of its bank register.
    bank: Option<u8>,
    regs: BTreeMap<(u32, Option<u8>), Written>,
    watching: bool,
    seen: u64,
}

impl Writes {
    /// Starts the record for `ranges` (`[[start, length], ...]`).
    pub(crate) fn watch(&mut self, m: &mut Machine, ranges: &[Value]) -> Result<Value> {
        if self.watching {
            bail!("watch_regs is given once");
        }
        let spans = refused()?;
        for r in ranges {
            let (start, len) = (num(&r[0])?, num(&r[1])?);
            let (a, z) = (u64::from(start), u64::from(start) + u64::from(len));
            if a < 0xA000_0000 || z > 0xA100_0000 {
                bail!("{start:#x}: not register space");
            }
            if spans.iter().any(|&(s, e)| a < e && z > s) {
                bail!("{start:#x}+{len:#x} touches a refused span");
            }
            m.add_watch(start, len, WATCH_WRITE, WatchAction::Log)?;
        }
        m.set_watch_cap(HIT_CAP);
        self.watching = true;
        Ok(json!(true))
    }

    /// Takes over the writes the machine logged since the last call.
    pub(crate) fn drain(&mut self, m: &mut Machine) -> Result<()> {
        if !self.watching {
            return Ok(());
        }
        let total = m.watch_hit_count();
        let hits = m.watch_hits();
        if total - self.seen > hits.len() as u64 {
            bail!("register writes were dropped (more than {HIT_CAP} in one slice): narrow the ranges");
        }
        for h in hits.iter().filter(|h| h.write) {
            let v = h.value.unwrap_or(0);
            let mut bank = None;
            if (XC_WINDOW..XC_WINDOW + 0x200).contains(&h.addr) {
                if h.addr == XC_WINDOW {
                    self.bank = u8::try_from(v & 0xFF).ok();
                    continue; // the bank select itself is not an observation: it follows the writes it serves
                }
                bank = self.bank;
            }
            let w = self.regs.entry((h.addr, bank)).or_default();
            w.count += 1;
            w.last = v;
            w.seq.extend_from_slice(&v.to_le_bytes());
            w.seq.push(h.size);
            if w.first.len() < 12 && !w.first.contains(&v) {
                w.first.push(v);
            }
        }
        self.seen = total;
        m.clear_watch_hits();
        Ok(())
    }

    /// What was written since the last report.
    pub(crate) fn report(&mut self, m: &mut Machine) -> Result<Value> {
        self.drain(m)?;
        let out: Map<String, Value> = std::mem::take(&mut self.regs)
            .into_iter()
            .map(|((a, bank), w)| {
                let digest = hex(&statefile::sha256(&w.seq)[..8]);
                let key = bank.map_or_else(|| format!("{a:#010x}"), |b| format!("{a:#010x}@{b:02x}"));
                (key, json!({"writes": w.count, "last": w.last, "first": w.first, "seq": digest}))
            })
            .collect();
        Ok(Value::Object(out))
    }
}
