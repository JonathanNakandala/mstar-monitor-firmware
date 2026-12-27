//! Register census of one bus trace: accesses per bank, and the last value of every byte in the panel banks.

use crate::banks::{BankName, lookup};
use crate::bus::{Access, bank_of};
use std::collections::{BTreeMap, BTreeSet};

/// The banks whose bytes are kept for the panel decode: DP-TX main stream and link (0x1130..0x113f), the port
/// rate/PHY blocks (0x111a..0x111f), AUX and training (0x112e, 0x112f) and the KTC/GP27U extra PHY (0x172c, 0x172d).
#[must_use]
pub fn is_panel_bank(bank: u32) -> bool {
    matches!(bank, 0x111a..=0x111f | 0x112e | 0x112f | 0x1130..=0x113f | 0x172c | 0x172d)
}

/// Counters of one bank.
#[derive(Debug, Default, Clone)]
pub struct BankStat {
    /// Read accesses.
    pub reads: u64,
    /// Write accesses.
    pub writes: u64,
    /// Distinct byte addresses written.
    pub written: BTreeSet<u32>,
    /// Instruction count of the first write.
    pub first_write: Option<u64>,
}

/// Last value, write count and instruction counts of one byte of a panel bank.
#[derive(Debug, Clone, Copy)]
pub struct ByteStat {
    /// Last value written.
    pub value: u8,
    /// Number of writes.
    pub writes: u32,
    /// Instruction count of the first write.
    pub first: u64,
    /// Instruction count of the last write.
    pub last: u64,
}

/// Everything one trace contributes.
#[derive(Debug, Default)]
pub struct Census {
    /// Per bank counters.
    pub banks: BTreeMap<u32, BankStat>,
    /// Per byte address in the panel banks.
    pub bytes: BTreeMap<u32, ByteStat>,
    /// Largest instruction count seen.
    pub last_icount: u64,
}

impl Census {
    /// Add one access.
    pub fn add(&mut self, a: &Access) {
        self.last_icount = self.last_icount.max(a.icount);
        let Some(bank) = bank_of(a.address) else { return };
        let stat = self.banks.entry(bank).or_default();
        if !a.write {
            stat.reads += 1;
            return;
        }
        stat.writes += 1;
        stat.first_write.get_or_insert(a.icount);
        for i in 0..u32::from(a.size) {
            let addr = a.address + i;
            stat.written.insert(addr);
            if is_panel_bank(bank) {
                let value = (a.value >> (8 * i)) as u8;
                let b =
                    self.bytes.entry(addr).or_insert(ByteStat { value, writes: 0, first: a.icount, last: a.icount });
                b.value = value;
                b.writes += 1;
                b.last = a.icount;
            }
        }
    }

    /// The value of the little-endian halfword at `address` (an even byte address) when both bytes were written.
    #[must_use]
    pub fn half(&self, address: u32) -> Option<u16> {
        let lo = self.bytes.get(&address)?.value;
        let hi = self.bytes.get(&(address + 1))?.value;
        Some(u16::from(lo) | u16::from(hi) << 8)
    }
}

/// TSV rows of the bank census: `family bank block tag reads writes distinct_bytes first_write_icount steps`.
#[must_use]
pub fn census_rows(family: &str, c: &Census, names: &[BankName]) -> Vec<String> {
    c.banks
        .iter()
        .map(|(bank, s)| {
            let (name, tag) = lookup(names, *bank).map_or(("unnamed", "U"), |n| (n.name.as_str(), n.tag.as_str()));
            let first = s.first_write.map_or_else(|| "-".to_string(), |v| v.to_string());
            format!(
                "{family}\t0x{bank:04x}\t{name}\t{tag}\t{}\t{}\t{}\t{first}\t{}",
                s.reads,
                s.writes,
                s.written.len(),
                c.last_icount
            )
        })
        .collect()
}

/// TSV rows of the panel bytes: `family handle address value writes first_icount last_icount`.
#[must_use]
pub fn panel_byte_rows(family: &str, c: &Census) -> Vec<String> {
    c.bytes
        .iter()
        .filter_map(|(addr, b)| {
            let handle = crate::bus::handle_of(*addr)?;
            Some(format!(
                "{family}\t0x{handle:06x}\t0x{addr:08x}\t0x{:02x}\t{}\t{}\t{}",
                b.value, b.writes, b.first, b.last
            ))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn w(address: u32, icount: u64, size: u8, value: u32) -> Access {
        Access { address, icount, write: true, size, value }
    }

    #[test]
    fn counts_per_bank_and_keeps_last_panel_bytes() {
        let mut c = Census::default();
        c.add(&w(0xa022_6010, 5, 1, 0x34));
        c.add(&w(0xa022_6011, 6, 1, 0x08));
        c.add(&w(0xa022_6010, 9, 2, 0x0fa0));
        c.add(&Access { write: false, ..w(0xa022_6010, 10, 1, 0) });
        c.add(&w(0xa000_0868, 11, 1, 0xc8));
        assert_eq!(c.half(0xa022_6010), Some(0x0fa0));
        let s = c.banks.get(&0x1130).unwrap();
        assert_eq!((s.reads, s.writes, s.written.len(), s.first_write), (1, 3, 2, Some(5)));
        assert!(!c.bytes.contains_key(&0xa000_0868), "GPIO is not a panel bank");
        let rows = census_rows("x", &c, &[]);
        assert!(rows.iter().any(|r| r.starts_with("x\t0x1130\tunnamed\tU\t1\t3\t2\t5\t11")));
    }
}
