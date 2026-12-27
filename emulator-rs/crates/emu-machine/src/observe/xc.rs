//! Which sub-bank was selected when a register of the two banked XC banks (0x102F, 0x102B) was accessed: the
//! register log alone cannot tell the sub-banks apart.

use std::collections::BTreeSet;

/// Byte address of register 0 of bank 0x102F and of bank 0x102B (the sub-bank selectors).
const SELECT: [u32; 2] = [0xA020_5E00, 0xA020_5600];
const BANK_BYTES: u32 = 0x200;
/// Sub-bank of an access before the first selection.
pub const XC_UNSELECTED: u16 = 0x100;

/// One distinct access: register address, sub-bank (or [`XC_UNSELECTED`]), store.
pub type XcAccess = (u32, u16, bool);

#[derive(Clone, Debug)]
pub(crate) struct XcLog {
    selected: [u16; 2],
    pub(crate) seen: BTreeSet<XcAccess>,
}

impl Default for XcLog {
    fn default() -> Self {
        Self { selected: [XC_UNSELECTED; 2], seen: BTreeSet::new() }
    }
}

impl XcLog {
    /// Follows selector stores always, records the other accesses while `record` is on.
    pub(crate) fn note(&mut self, record: bool, addr: u32, write: bool, value: Option<u32>) {
        for (select, selected) in SELECT.iter().zip(&mut self.selected) {
            if addr == *select {
                if let (true, Some(v)) = (write, value) {
                    *selected = u16::from(v.to_le_bytes()[0]);
                }
            } else if record && addr > *select && addr < select + BANK_BYTES {
                self.seen.insert((addr, *selected, write));
            }
        }
    }
}
