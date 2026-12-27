//! Pixel formats of the engine, as ARGB8888 inside the model. The 5-to-8 bit widening, the truncation on the way back
//! and the alpha bit threshold are choices, not measurements (grade I).

// x, y, w, h, a, r, g, b and the like are the domain's own names.
#![allow(clippy::many_single_char_names)]

use emu_bus::{Ram, Region};
use emu_core::{EmuResult, Width};

/// Format codes of register 0x34.
pub(super) const I1: u32 = 0;
pub(super) const I2: u32 = 1;
pub(super) const I4: u32 = 2;
pub(super) const I8: u32 = 4;
pub(crate) const RGB565: u32 = 8;
pub(crate) const ARGB1555: u32 = 9;
pub(crate) const ARGB4444: u32 = 0xA;
/// ARGB1555 as a destination.
pub(super) const ARGB1555_DST: u32 = 0xC;
pub(super) const ARGB8888: u32 = 0xF;

/// Bits of one pixel, or `None` for a format the model does not have.
pub(super) fn bits(fmt: u32) -> Option<u32> {
    match fmt {
        I1 => Some(1),
        I2 => Some(2),
        I4 => Some(4),
        I8 => Some(8),
        RGB565 | ARGB1555 | ARGB4444 | ARGB1555_DST => Some(16),
        ARGB8888 => Some(32),
        _ => None,
    }
}

fn wide5(v: u32) -> u32 {
    v << 3 | v >> 2
}

fn argb(a: u32, r: u32, g: u32, b: u32) -> u32 {
    a << 24 | r << 16 | g << 8 | b
}

/// The ARGB value of a stored pixel. Palette formats give the index (looked up by the caller).
pub(crate) fn expand(fmt: u32, v: u32) -> u32 {
    match fmt {
        ARGB1555 | ARGB1555_DST => argb((v >> 15 & 1) * 255, wide5(v >> 10 & 31), wide5(v >> 5 & 31), wide5(v & 31)),
        ARGB4444 => argb((v >> 12) * 17, (v >> 8 & 15) * 17, (v >> 4 & 15) * 17, (v & 15) * 17),
        RGB565 => argb(255, wide5(v >> 11 & 31), (v >> 5 & 63) << 2 | (v >> 9 & 3), wide5(v & 31)),
        _ => v,
    }
}

/// The stored value of an ARGB pixel in a direct-colour format.
pub(super) fn pack(fmt: u32, c: u32) -> u32 {
    let [a, r, g, b] = c.to_be_bytes().map(u32::from);
    match fmt {
        ARGB1555 | ARGB1555_DST => u32::from(a >= 128) << 15 | (r >> 3) << 10 | (g >> 3) << 5 | b >> 3,
        ARGB4444 => (a >> 4) << 12 | (r >> 4) << 8 | (g >> 4) << 4 | b >> 4,
        RGB565 => (r >> 3) << 11 | (g >> 2) << 5 | b >> 3,
        _ => c,
    }
}

/// A buffer in DRAM.
#[derive(Clone, Copy, Debug)]
pub(super) struct Surface {
    pub(super) base: u32,
    pub(super) pitch: u32,
    pub(super) fmt: u32,
}

impl Surface {
    /// Byte address of pixel (x, y) and, for formats under a byte, its shift (first pixel in the high bits).
    fn at(&self, x: u32, y: u32, bpp: u32) -> (u32, u32) {
        let bit = u64::from(x) * u64::from(bpp);
        let byte = self.base.wrapping_add(y.wrapping_mul(self.pitch)).wrapping_add((bit / 8) as u32);
        let shift = if bpp < 8 { 8 - bpp - (bit % 8) as u32 } else { 0 };
        (byte, shift)
    }

    fn width(bpp: u32) -> Width {
        match bpp {
            16 => Width::Half,
            32 => Width::Word,
            _ => Width::Byte,
        }
    }

    /// The stored value at (x, y).
    pub(super) fn load(&self, ram: &mut Ram, x: u32, y: u32) -> EmuResult<u32> {
        let bpp = bits(self.fmt).unwrap_or(8);
        let (at, shift) = self.at(x, y, bpp);
        let v = ram.read(at, Self::width(bpp))?;
        Ok(if bpp < 8 { v >> shift & ((1 << bpp) - 1) } else { v })
    }

    /// Stores a value of a format of 8 bits or more.
    pub(super) fn store(&self, ram: &mut Ram, x: u32, y: u32, v: u32) -> EmuResult<()> {
        let bpp = bits(self.fmt).unwrap_or(8).max(8);
        let (at, _) = self.at(x, y, bpp);
        ram.write(at, Self::width(bpp), v & Self::width(bpp).mask())
    }
}
