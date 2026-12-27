//! The `documented.py` data: accepted ranges and strobe bits, from a generated file.

use crate::table::{Access, Kind};
use emu_core::{EmuError, EmuResult};
use std::collections::BTreeMap;

/// `data/documented.tsv`: addresses, access, tags and masks only, no prose.
const EMBEDDED: &str = include_str!("../data/documented.tsv");

/// `data/rust_documented.tsv`: ranges for registers this emulator models on its own evidence (same line format).
const RUST_ONLY: &str = include_str!("../data/rust_documented.tsv");

/// One accepted address range.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Documented {
    /// First byte address.
    pub first: u32,
    /// Last byte address, inclusive.
    pub last: u32,
    /// Access allowed.
    pub access: Access,
    /// Evidence tag: `C`, `I` or `U`.
    pub tag: char,
    /// For the XC window: only while this sub-bank is selected.
    pub subbank: Option<u8>,
}

impl Documented {
    /// Python `Documented.allows`: the start address is in range, the kind is allowed and the sub-bank matches.
    #[must_use]
    pub fn allows(&self, addr: u32, kind: Kind, subbank: u8) -> bool {
        self.first <= addr && addr <= self.last && self.access.allows(kind) && self.subbank.is_none_or(|s| s == subbank)
    }
}

/// Everything in the generated file.
#[derive(Clone, Debug, Default)]
pub struct DocumentedData {
    /// `DOCUMENTED` then `AFTER_LOCK`, in lookup order.
    pub ranges: Vec<Documented>,
    /// `SELF_CLEARING`: byte address to mask.
    pub self_clearing: BTreeMap<u32, u8>,
    /// `SELF_CLEARING_SUBBANK`: (sub-bank, byte address) to mask.
    pub self_clearing_sub: BTreeMap<(u8, u32), u8>,
}

fn hex(s: &str) -> EmuResult<u32> {
    u32::from_str_radix(s.trim_start_matches("0x"), 16).map_err(|_| EmuError::InvalidImage(format!("bad number {s}")))
}

impl DocumentedData {
    /// The data checked in with this crate: the generated file, then the Rust-only additions.
    #[must_use]
    pub fn embedded() -> Self {
        let mut data = Self::parse(EMBEDDED).unwrap_or_default();
        let extra = Self::parse(RUST_ONLY).unwrap_or_default();
        data.ranges.extend(extra.ranges);
        data.self_clearing.extend(extra.self_clearing);
        data.self_clearing_sub.extend(extra.self_clearing_sub);
        data
    }

    /// Parses the tab-or-space separated file.
    ///
    /// # Errors
    /// [`EmuError::InvalidImage`] on a malformed line.
    pub fn parse(text: &str) -> EmuResult<Self> {
        let mut out = Self::default();
        for line in text.lines().filter(|l| !l.starts_with('#') && !l.trim().is_empty()) {
            let f: Vec<&str> = line.split_whitespace().collect();
            let bad = || EmuError::InvalidImage(format!("bad documented line: {line}"));
            match f.as_slice() {
                ["range", _layer, first, last, access, tag, sub] => out.ranges.push(Documented {
                    first: hex(first)?,
                    last: hex(last)?,
                    access: Access::parse(access).ok_or_else(bad)?,
                    tag: tag.chars().next().ok_or_else(bad)?,
                    subbank: if *sub == "-" { None } else { Some(hex(sub)? as u8) },
                }),
                ["sc", addr, mask] => {
                    out.self_clearing.insert(hex(addr)?, hex(mask)? as u8);
                }
                ["scsub", sub, addr, mask] => {
                    out.self_clearing_sub.insert((hex(sub)? as u8, hex(addr)?), hex(mask)? as u8);
                }
                _ => return Err(bad()),
            }
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn embedded_data_is_present() {
        let d = DocumentedData::embedded();
        assert!(d.ranges.len() > 90, "{}", d.ranges.len());
        assert_eq!(d.self_clearing.get(&0xa020_5705), Some(&1));
        assert_eq!(d.self_clearing_sub.len(), 6);
    }

    #[test]
    fn subbank_gates_a_range() {
        let d = DocumentedData::embedded();
        let hit = |sb| d.ranges.iter().any(|r| r.allows(0xa020_5ebc, Kind::Write, sb));
        assert!(hit(0x77) && !hit(0x01));
    }

    #[test]
    fn malformed_lines_fail() {
        assert!(DocumentedData::parse("range x 1").is_err());
    }
}
