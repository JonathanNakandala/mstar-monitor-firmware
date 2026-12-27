//! Strobe bits the firmware sets and then polls until clear: they read as 0 whatever was written.

use super::{RegisterRule, RuleCtx};
use crate::DocumentedData;
use crate::xc::{XC_BANK, XC_BANK_END};
use std::collections::BTreeMap;

/// The boot's own strobes: keyed by the start address of the access, the mask applies
/// to the low byte of the value. These addresses are special (exempt from the table).
#[derive(Debug, Clone, Default)]
pub struct SelfClearStart {
    masks: BTreeMap<u32, u32>,
}

impl SelfClearStart {
    /// The four command-busy bits (0x80) and the gamma table port write strobe (bit 3) [C, `devices.py`].
    #[must_use]
    pub fn boot() -> Self {
        let mut masks: BTreeMap<u32, u32> =
            [0xA020_5E09, 0xA020_5E15, 0xA020_5E21, 0xA020_5E2D].into_iter().map(|a| (a, 0x80)).collect();
        masks.insert(0xA020_5FE0, 0x08);
        Self { masks }
    }
}

impl SelfClearStart {
    /// Strobes of a board's own: the bits of `mask` of the byte at each of `addrs` read as 0 (from its profile).
    #[must_use]
    pub fn with(addrs: &[u32], mask: u32) -> Self {
        Self { masks: addrs.iter().map(|a| (*a, mask)).collect() }
    }
}

impl RegisterRule for SelfClearStart {
    fn name(&self) -> &'static str {
        "self-clear-start"
    }

    fn special(&self) -> Vec<u32> {
        self.masks.keys().copied().collect()
    }

    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        super::exact(self.special())
    }

    fn clear_mask(&self, addr: u32, _size: u32, _cx: &RuleCtx<'_>) -> u32 {
        self.masks.get(&addr).copied().unwrap_or(0)
    }
}

/// The `documented.py` strobes: a mask per byte (shifted into place for wider accesses), and per XC sub-bank.
#[derive(Debug, Clone, Default)]
pub struct SelfClearDocumented {
    bytes: BTreeMap<u32, u8>,
    sub: BTreeMap<(u8, u32), u8>,
}

impl SelfClearDocumented {
    /// From the generated data.
    #[must_use]
    pub fn new(docs: &DocumentedData) -> Self {
        Self { bytes: docs.self_clearing.clone(), sub: docs.self_clearing_sub.clone() }
    }
}

impl RegisterRule for SelfClearDocumented {
    fn name(&self) -> &'static str {
        "self-clear-documented"
    }

    /// A masked byte reads under any access that covers it, so the starts are the byte and the three before it; the
    /// sub-bank masks apply to starts in the window.
    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        let mut out: Vec<(u32, u32)> = self.bytes.keys().map(|a| (a.saturating_sub(3), *a)).collect();
        out.push((XC_BANK + 1, XC_BANK_END - 1));
        Some(out)
    }

    fn clear_mask(&self, addr: u32, size: u32, cx: &RuleCtx<'_>) -> u32 {
        let mut mask = 0;
        for i in 0..size {
            mask |= u32::from(self.bytes.get(&addr.wrapping_add(i)).copied().unwrap_or(0)) << (8 * i);
        }
        if XC_BANK < addr && addr < XC_BANK_END {
            let sb = cx.latch.subbank();
            for i in 0..size {
                mask |= u32::from(self.sub.get(&(sb, addr.wrapping_add(i))).copied().unwrap_or(0)) << (8 * i);
            }
        }
        mask
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::XcLatch;

    #[test]
    fn documented_masks_shift_and_gate_by_subbank() {
        let mut latch = XcLatch::new();
        let r = SelfClearDocumented::new(&DocumentedData::embedded());
        assert_eq!(r.clear_mask(0xA020_5704, 2, &RuleCtx { latch: &latch, phase: "" }), 0x100);
        assert_eq!(r.clear_mask(0xA020_5F05, 1, &RuleCtx { latch: &latch, phase: "" }), 0);
        latch.store(XC_BANK, 1, 0x23);
        assert_eq!(r.clear_mask(0xA020_5F05, 1, &RuleCtx { latch: &latch, phase: "" }), 1);
    }

    #[test]
    fn boot_strobes_mask_the_start_address_only() {
        let latch = XcLatch::new();
        let cx = RuleCtx { latch: &latch, phase: "" };
        let r = SelfClearStart::boot();
        assert_eq!(r.clear_mask(0xA020_5E09, 4, &cx), 0x80);
        assert_eq!(r.clear_mask(0xA020_5E08, 4, &cx), 0);
    }
}
