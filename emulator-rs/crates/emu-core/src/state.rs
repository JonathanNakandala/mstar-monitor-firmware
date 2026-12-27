//! The fields of the state hash. The hash covers DRAM, SRAM, registers,
//! flags, pc, icount, SPRs, interrupts, skipped delays, the count of executed instructions and the bus latch.
//! Python and Rust cannot share one digest of a `repr()`, so they share THIS field set and compare it field by
//! field (differential tests), and each also derives a digest from it for quick equality.

/// A comparable image of the machine state. Large memories are carried as a SHA-256 digest of their bytes.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct StateFields {
    /// SHA-256 of the whole DRAM image (256 MiB, fill 0x5A where never written).
    pub dram_sha256: [u8; 32],
    /// SHA-256 of the on-chip SRAM (64 KiB).
    pub sram_sha256: [u8; 32],
    /// General-purpose registers r0..r31.
    pub r: [u32; 32],
    /// The three flag bytes the Python core keeps in `Cpu.f`.
    pub f: [u8; 3],
    /// Program counter.
    pub pc: u32,
    /// Instructions executed.
    pub icount: u64,
    /// SPR values, sorted by number.
    pub sprs: Vec<(u16, u32)>,
    /// Ticks delivered (`Machine.interrupts`).
    pub interrupts: u64,
    /// Stock delay routines skipped (`Machine.skipped_delays`).
    pub skipped_delays: u64,
    /// Number of distinct executed (address, raw) pairs (`len(Cpu.executed)`).
    pub executed_len: u64,
    /// The plain-latch byte file (`Bus.latch`), sorted by byte address.
    pub latch: Vec<(u64, u8)>,
}

impl StateFields {
    /// Names of the fields that differ from `other`, for readable differential-test failures.
    #[must_use]
    pub fn diff(&self, other: &Self) -> Vec<&'static str> {
        let checks: [(&'static str, bool); 11] = [
            ("dram", self.dram_sha256 != other.dram_sha256),
            ("sram", self.sram_sha256 != other.sram_sha256),
            ("r", self.r != other.r),
            ("f", self.f != other.f),
            ("pc", self.pc != other.pc),
            ("icount", self.icount != other.icount),
            ("sprs", self.sprs != other.sprs),
            ("interrupts", self.interrupts != other.interrupts),
            ("skipped_delays", self.skipped_delays != other.skipped_delays),
            ("executed_len", self.executed_len != other.executed_len),
            ("latch", self.latch != other.latch),
        ];
        checks.into_iter().filter(|(_, d)| *d).map(|(n, _)| n).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn equal_states_have_no_diff_and_changes_are_named() {
        let a = StateFields::default();
        let mut b = a.clone();
        assert!(a.diff(&b).is_empty());
        b.pc = 4;
        b.icount = 1;
        assert_eq!(a.diff(&b), ["pc", "icount"]);
    }
}
