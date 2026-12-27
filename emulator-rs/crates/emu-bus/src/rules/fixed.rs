//! Read-only status registers that always give one value.

use super::{RegisterRule, RuleCtx};
use emu_core::EmuResult;
use std::collections::BTreeMap;

/// Registers whose reads return a constant, ignoring writes. Matches
/// on the start address of an access only, like Python.
#[derive(Debug, Clone, Default)]
pub struct FixedRead {
    values: BTreeMap<u32, u32>,
}

impl FixedRead {
    /// An empty rule.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// Adds a register.
    #[must_use]
    pub fn with(mut self, addr: u32, value: u32) -> Self {
        self.values.insert(addr, value);
        self
    }

    /// A rule from `(address, value)` pairs (a board profile's `fixed_reads`).
    #[must_use]
    pub fn from_pairs(pairs: &[(u32, u32)]) -> Self {
        pairs.iter().fold(Self::new(), |r, (a, v)| r.with(*a, *v))
    }

    /// The constants of `devices.py` [C, each an assumption chosen so the stock boot takes its success path]: the
    /// delay timer (always expired), the DRAM-controller training status registers (bit 15 done), and the status
    /// words the application polls.
    #[must_use]
    pub fn boot() -> Self {
        let miu = [0xA024_4000, 0xA024_4A00, 0xA024_5400, 0xA024_41C0, 0xA024_44F0, 0xA024_4EF0, 0xA024_58F0];
        let mut r = Self::new().with(0xA000_5844, 1);
        for a in miu {
            r = r.with(a, 0x8000);
        }
        [
            (0xA020_7509, 0x40),
            (0xA020_7505, 0x10),
            (0xA000_13B8, 0x01),
            (0xA000_1BB8, 0x01),
            (0xA020_501C, 0xF880),
            (0xA022_4018, 0x00),
            (0xA022_4019, 0x02),
        ]
        .into_iter()
        .fold(r, |r, (a, v)| r.with(a, v))
    }
}

impl RegisterRule for FixedRead {
    fn name(&self) -> &'static str {
        "fixed-read"
    }

    fn special(&self) -> Vec<u32> {
        self.values.keys().copied().collect()
    }

    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        super::exact(self.special())
    }

    fn read(&mut self, addr: u32, _size: u32, _cx: &RuleCtx<'_>) -> EmuResult<Option<u32>> {
        Ok(self.values.get(&addr).copied())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::XcLatch;

    #[test]
    fn answers_only_listed_addresses() {
        let latch = XcLatch::new();
        let cx = RuleCtx { latch: &latch, phase: "app" };
        let mut r = FixedRead::boot();
        assert_eq!(r.read(0xA000_5844, 4, &cx), Ok(Some(1)));
        assert_eq!(r.read(0xA024_4000, 2, &cx), Ok(Some(0x8000)));
        assert_eq!(r.read(0xA000_5845, 1, &cx), Ok(None));
        assert_eq!(r.special().len(), 15);
    }
}
