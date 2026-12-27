//! Special-purpose registers: the Python `SPRS` assumption table and the values kept for them.
//!
//! An SPR number outside the table (and outside the extras a scenario adds, Python `spr_extra`) stops the run with
//! `UnknownRegister` [C: `cpu.py`]. Values are plain 32-bit latches; the only SPRs with behaviour are SR, EPCR, ESR
//! (exception entry and `rfe`; bits 9 and 10 of SR mirror F and CY, see `Cpu::sr`) and `MUL_HIGH` (written by `bn.mulu`).

use emu_core::{Addr, EmuError, EmuResult, Spr};
use std::collections::{BTreeMap, BTreeSet};

/// SR: supervision register (kept as a value; interrupt and cache enable bits have no effect).
pub const SR: u16 = 0x0011;
/// EPCR: exception program counter.
pub const EPCR: u16 = 0x0020;
/// EEAR: the address of a faulting access (the vendor simulator's numbering, as in `OpenRISC`).
pub const EEAR: u16 = 0x0030;
/// ESR: SR saved at the exception (the vendor simulator's numbering, as in `OpenRISC`).
pub const ESR: u16 = 0x0040;
/// SR bit 9: reads the compare flag F, writing it sets F (vendor simulator).
pub const SR_F: u32 = 1 << 9;
/// SR bit 10: reads the carry flag CY, writing it sets CY (vendor simulator).
pub const SR_CY: u32 = 1 << 10;
/// High word of the last `bn.mul`/`bn.mulu`, as the vendor simulator keeps it.
pub const MUL_HIGH: u16 = 0x2808;

/// The assumption table: SPR number and what is assumed.
pub const SPR_TABLE: &[(u16, &str)] = &[
    (0x0011, "SR: kept as a value; TEE (bit 1) gates a pending tick, IEE and the cache bits have no effect"),
    (0x2000, "instruction-cache SPR: write ignored, no cache"),
    (0x2002, "instruction-cache line invalidate: ignored, no cache"),
    (0x2003, "instruction-cache SPR: write ignored, no cache"),
    (
        0x4800,
        "interrupt mask: kept as a value; no external interrupt is delivered (none is in the vendor simulator either)",
    ),
    (0x4802, "interrupt status: kept as a value"),
    (0x0020, "EPCR: exception program counter, written by take() and read back by rfe"),
    (0x0030, "EEAR: the address of an alignment or bus fault"),
    (0x0040, "ESR: SR saved at the exception, restored by rfe"),
    (0x2801, "MAC low word: kept as a value (the stock exception stub saves it)"),
    (0x2802, "MAC high word: kept as a value"),
    (0x2803, "MAC control: kept as a value"),
    (0x2808, "high word of the last bn.mul/bn.mulu, as the vendor simulator keeps it"),
    (
        0x5000,
        "tick timer mode: kept as a value (IE and IP bits and a write dropping a pending tick); the machine delivers its tick itself",
    ),
    (0x5001, "tick timer count: kept as a value (the simulator counts simulated time, not modelled)"),
];

/// The SPR values and write counts.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SprFile {
    values: BTreeMap<u16, u32>,
    writes: BTreeMap<u16, u64>,
    extra: BTreeSet<u16>,
}

impl Default for SprFile {
    fn default() -> Self {
        Self { values: BTreeMap::from([(SR, 1)]), writes: BTreeMap::new(), extra: BTreeSet::new() }
    }
}

impl SprFile {
    /// Whether `spr` is in the assumption table or the extras.
    #[must_use]
    pub fn is_known(&self, spr: u32) -> bool {
        u16::try_from(spr).is_ok_and(|n| SPR_TABLE.iter().any(|(k, _)| *k == n) || self.extra.contains(&n))
    }

    /// Adds an SPR to the assumption table for this run.
    pub fn allow(&mut self, spr: u16) {
        self.extra.insert(spr);
    }

    /// `mfspr`: a known SPR reads its value, 0 if never written.
    ///
    /// # Errors
    /// `UnknownRegister` (the SPR number as an address) for an SPR outside the table.
    pub fn read(&self, spr: u32) -> EmuResult<u32> {
        if !self.is_known(spr) {
            return Err(EmuError::UnknownRegister(Addr::new(spr)));
        }
        Ok(u16::try_from(spr).ok().and_then(|n| self.values.get(&n)).copied().unwrap_or(0))
    }

    /// `mtspr`: stores the value and counts the write.
    ///
    /// # Errors
    /// `UnknownRegister` for an SPR outside the table.
    pub fn write(&mut self, spr: u32, value: u32) -> EmuResult<()> {
        if !self.is_known(spr) {
            return Err(EmuError::UnknownRegister(Addr::new(spr)));
        }
        if let Ok(n) = u16::try_from(spr) {
            self.values.insert(n, value);
            *self.writes.entry(n).or_insert(0) += 1;
        }
        Ok(())
    }

    /// The value of a table SPR with no check (0 if absent), for the exception machinery.
    #[must_use]
    pub fn get(&self, spr: u16) -> u32 {
        self.values.get(&spr).copied().unwrap_or(0)
    }

    /// Sets a value with no check and no write count.
    pub fn set(&mut self, spr: u16, value: u32) {
        self.values.insert(spr, value);
    }

    /// Typed read for callers holding a [`Spr`].
    #[must_use]
    pub fn value(&self, spr: Spr) -> u32 {
        self.get(spr.0)
    }

    /// Values sorted by number, the `StateFields.sprs` shape.
    #[must_use]
    pub fn sorted(&self) -> Vec<(u16, u32)> {
        self.values.iter().map(|(k, v)| (*k, *v)).collect()
    }

    /// How many `mtspr` writes each SPR has seen.
    #[must_use]
    pub fn write_counts(&self) -> &BTreeMap<u16, u64> {
        &self.writes
    }

    /// Replaces the values and write counts (snapshot restore); the extras stay.
    pub fn restore(&mut self, values: BTreeMap<u16, u32>, writes: BTreeMap<u16, u64>) {
        self.values = values;
        self.writes = writes;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unknown_spr_is_refused_and_known_reads_zero_until_written() {
        let mut s = SprFile::default();
        assert_eq!(s.read(0x2000), Ok(0));
        assert_eq!(s.read(0x1234), Err(EmuError::UnknownRegister(Addr::new(0x1234))));
        assert_eq!(s.read(0x1_0011), Err(EmuError::UnknownRegister(Addr::new(0x1_0011))));
        s.write(0x2000, 7).unwrap();
        assert_eq!((s.read(0x2000), s.write_counts().get(&0x2000)), (Ok(7), Some(&1)));
        s.allow(0x1234);
        assert_eq!(s.read(0x1234), Ok(0));
    }

    #[test]
    fn sr_starts_at_one() {
        assert_eq!(SprFile::default().sorted(), [(SR, 1)]);
    }
}
