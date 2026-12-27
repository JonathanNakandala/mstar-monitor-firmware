//! The DRAM a drawn command touches, for the data-cache checker: the destination rows (read too when blending or keeping
//! the destination alpha) and the source rectangle. A rectangle per row, so it over-approximates colour keys.

use super::{Regs, blit, pixel};
use emu_bus::{HwAccess, SharedRam};

/// Columns `x0..=x1` of rows `y0..=y1` of a surface.
fn rows(dram: &SharedRam, write: bool, (base, pitch, fmt): (u32, u32, u32), [x0, y0, x1, y1]: [i32; 4]) {
    let Some(bits) = pixel::bits(fmt) else { return };
    let (Ok(x0), Ok(y0), Ok(x1), Ok(y1)) = (u32::try_from(x0), u32::try_from(y0), u32::try_from(x1), u32::try_from(y1))
    else {
        return;
    };
    if x1 < x0 || y1 < y0 {
        return;
    }
    let first = x0 * bits / 8;
    let len = ((x1 + 1) * bits).div_ceil(8) - first;
    for y in y0..=y1 {
        let start = base.wrapping_add(y * pitch).wrapping_add(first);
        dram.note_hw(HwAccess { by: "ge", write, start, len });
    }
}

/// Notes the accesses of the command in `regs` (only while the log is on).
pub(super) fn note(dram: &SharedRam, regs: &Regs) {
    if !dram.hw_logging() {
        return;
    }
    let (x0, y0, x1, y1) = blit::clipped(regs);
    let fmt = regs.r(0x34);
    let dst = (regs.pair(0x26), regs.r(0x33), fmt >> 8 & 0x1f);
    if regs.r(0x60) >> 4 & 7 == 4 {
        let (sx, sy, w, h) = (regs.s(0x6C), regs.s(0x6D), regs.s(0x6E), regs.s(0x6F));
        rows(dram, false, (regs.pair(0x20), regs.r(0x30), fmt & 0x1f), [sx.max(0), sy.max(0), sx + w - 1, sy + h - 1]);
    }
    let keeps_destination = regs.r(0x00) & 4 != 0 || regs.r(0x12) >> 8 & 0x1f == 2;
    if keeps_destination {
        rows(dram, false, dst, [x0, y0, x1, y1]);
    }
    rows(dram, true, dst, [x0, y0, x1, y1]);
}
