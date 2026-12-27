//! The OSD layers (GOP, banks 0x1202 to 0x120D): what of DRAM is on screen, where, how large, with which transparency
//! and palette. This is a decoder of the register stores, not a port: the caller feeds it the writes (a watch over
//! [`BASE`]..[`BASE`]+[`LEN`]). The fields come from driver code for another `MStar` chip and agree with what the firmware
//! of five monitors writes [C], except these, **known from the driver code only [I]:** formats 1 and 4, the palette, the
//! stretch ratio and the pixel-alpha bit.

mod compose;
#[cfg(test)]
mod tests;

pub use compose::{MAX_SIDE, Screen};

use std::fmt::Write as _;

/// First register byte (bank 0x1202).
pub const BASE: u32 = 0xA024_0400;
/// Bytes of the twelve banks.
pub const LEN: u32 = 0x1800;
/// Bytes of one bank.
const BANK: u32 = 0x200;
/// Number of GOPs; each has a main bank, a window bank and an extension bank.
const GOPS: usize = 4;

// Main bank registers (16 bit, register n at byte 4n).
const CTRL0: u32 = 0x00;
const PAL_LOW: u32 = 0x03;
const PAL_HIGH: u32 = 0x04;
const PAL_CTRL: u32 = 0x05;
const KEY_LOW: u32 = 0x24;
const KEY_HIGH: u32 = 0x25;
const PLANE_HALF_W: u32 = 0x30;
const PLANE_H: u32 = 0x31;
const PLANE_X: u32 = 0x32;
const PLANE_Y: u32 = 0x34;
/// Panel pixels per step of the plane's horizontal position (inferred): the Samsung's centred popups store
/// `(panel - window) / 2 / 4` rounded down to even. Vertical counts lines.
const PLANE_X_UNIT: u32 = 4;
const H_RATIO: u32 = 0x35;
const V_RATIO: u32 = 0x36;
// Window bank registers.
const WIN_CTRL: u32 = 0x00;
const ADDR_LOW: u32 = 0x01;
const X_START: u32 = 0x04;
const X_END: u32 = 0x05;
const Y_START: u32 = 0x06;
const Y_END: u32 = 0x08;
const PITCH: u32 = 0x09;
const ALPHA: u32 = 0x0A;
const DRAM_OFFSET_LOW: u32 = 0x0C;
// Extension bank: scaler input and output size (inferred from the firmware; the driver code does not have it).
const SCALE_IN_W: u32 = 0x28;

/// CTRL0 bits that switch the transparent colour on.
const KEY_ENABLE: u32 = 0x0800 | 0x0020;
/// Stretch ratio meaning 1:1.
const UNIT_RATIO: u64 = 0x1000;

/// Window pixel formats of the GOP (codes of the window control register, bits 4 to 8).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Format {
    /// RGB565.
    Rgb565,
    /// ARGB4444.
    Argb4444,
    /// 8-bit palette.
    I8,
    /// ARGB8888.
    Argb8888,
    /// ARGB1555.
    Argb1555,
}

impl Format {
    fn from_code(code: u32) -> Option<Self> {
        match code {
            1 => Some(Self::Rgb565),
            2 => Some(Self::Argb4444),
            4 => Some(Self::I8),
            5 => Some(Self::Argb8888),
            6 => Some(Self::Argb1555),
            _ => None,
        }
    }

    /// Bytes of one pixel.
    #[must_use]
    pub fn bytes(self) -> u32 {
        match self {
            Self::I8 => 1,
            Self::Argb8888 => 4,
            _ => 2,
        }
    }
}

/// One enabled window, resolved to source pixels in DRAM and a rectangle on the panel.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Layer {
    /// Which GOP.
    pub gop: usize,
    /// Pixel format.
    pub format: Format,
    /// DRAM address of the buffer's first pixel.
    pub base: u32,
    /// First source pixel shown (from the DRAM offset).
    pub src: (u32, u32),
    /// Source pixels shown.
    pub size: (u32, u32),
    /// Pixels per source row.
    pub pitch: u32,
    /// Panel position of the first shown pixel.
    pub at: (u32, u32),
    /// Horizontal scale as (output, input).
    pub scale_x: (u64, u64),
    /// Vertical scale as (output, input).
    pub scale_y: (u64, u64),
    /// Window alpha, 0 to 255.
    pub coefficient: u8,
    /// The pixel's own alpha counts (window control bit 14).
    pub pixel_alpha: bool,
    /// Transparent colour, 0x00RRGGBB.
    pub key: Option<u32>,
}

/// The stored registers and palettes of the four GOPs.
#[derive(Clone)]
pub struct Gop {
    bytes: Vec<u8>,
    palettes: [[u32; 256]; GOPS],
}

impl Default for Gop {
    fn default() -> Self {
        Self { bytes: vec![0; LEN as usize], palettes: [[0; 256]; GOPS] }
    }
}

impl std::fmt::Debug for Gop {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Gop").finish_non_exhaustive()
    }
}

impl Gop {
    /// Takes in one store of `size` bytes at `addr`; stores outside the banks are ignored.
    pub fn note(&mut self, addr: u32, size: u32, value: u32) {
        for i in 0..size.min(4) {
            let Some(at) = addr.wrapping_add(i).checked_sub(BASE).filter(|a| *a < LEN) else { continue };
            if let Some(b) = self.bytes.get_mut(at as usize) {
                *b = (value >> (8 * i)) as u8;
            }
            // The palette entry is taken when the byte holding the write strobe (bit 8) is stored with it set.
            let gop = (at / (3 * BANK)) as usize;
            if at % (3 * BANK) == PAL_CTRL * 4 + 1 && value >> (8 * i) & 1 != 0 {
                let index = self.reg(gop * 3, PAL_CTRL) & 0xff;
                let colour = self.pair(gop * 3, PAL_LOW, PAL_HIGH);
                if let Some(slot) = self.palettes.get_mut(gop).and_then(|p| p.get_mut(index as usize)) {
                    *slot = colour;
                }
            }
        }
    }

    /// Register `n` of bank `bank` (0 is bank 0x1202).
    fn reg(&self, bank: usize, n: u32) -> u32 {
        let at = bank * BANK as usize + 4 * n as usize;
        let byte = |i: usize| u32::from(self.bytes.get(i).copied().unwrap_or(0));
        byte(at) | byte(at + 1) << 8
    }

    fn pair(&self, bank: usize, low: u32, high: u32) -> u32 {
        self.reg(bank, low) | self.reg(bank, high) << 16
    }

    /// Palette of a GOP, ARGB.
    #[must_use]
    pub fn palette(&self, gop: usize) -> Option<&[u32; 256]> {
        self.palettes.get(gop)
    }

    /// The size of the output plane: the largest one any GOP with an enabled window declares.
    #[must_use]
    pub fn plane(&self) -> (u32, u32) {
        (0..GOPS)
            .filter(|g| self.reg(g * 3 + 1, WIN_CTRL) & 1 != 0)
            .map(|g| (2 * self.reg(g * 3, PLANE_HALF_W), self.reg(g * 3, PLANE_H)))
            .fold((0, 0), |a, b| (a.0.max(b.0), a.1.max(b.1)))
    }

    /// Each enabled window (window 0 of each GOP), bottom first. A window the model cannot show is returned as the
    /// reason.
    #[must_use]
    pub fn layers(&self) -> Vec<Result<Layer, String>> {
        let mut out: Vec<Result<Layer, String>> = Vec::new();
        for gop in 0..GOPS {
            if self.reg(gop * 3 + 1, WIN_CTRL) & 1 == 0 {
                continue;
            }
            let first = out.iter().find_map(|l| l.as_ref().ok()).map(|l| (l.base, l.scale_x));
            out.push(self.layer(gop, first));
        }
        out
    }

    fn layer(&self, gop: usize, first: Option<(u32, (u64, u64))>) -> Result<Layer, String> {
        let (main, win, ext) = (gop * 3, gop * 3 + 1, gop * 3 + 2);
        let ctrl = self.reg(win, WIN_CTRL);
        let code = ctrl >> 4 & 0x1f;
        let format = Format::from_code(code).ok_or_else(|| format!("GOP{gop}: window format {code} not modelled"))?;
        let base = self.pair(win, ADDR_LOW, ADDR_LOW + 1);
        let pitch = self.reg(win, PITCH);
        let mut width = self.reg(win, X_END).saturating_sub(self.reg(win, X_START));
        let mut height = self.reg(win, Y_END).saturating_sub(self.reg(win, Y_START));
        let ratio = |r: u32| match u64::from(self.reg(main, r)) {
            0 => (1, 1),
            v => (UNIT_RATIO, v),
        };
        let (mut scale_x, mut scale_y) = (ratio(H_RATIO), ratio(V_RATIO));
        let [in_w, in_h, out_w, out_h] = [0, 1, 2, 3].map(|i| self.reg(ext, SCALE_IN_W + i));
        if in_w != 0 && in_h != 0 && out_w != 0 && out_h != 0 {
            (scale_x, scale_y) = ((out_w.into(), in_w.into()), (out_h.into(), in_h.into()));
            (width, height) = (width.min(in_w), height.min(in_h));
        }
        if width == 0 || height == 0 || pitch == 0 || base == 0 {
            return Err(format!("GOP{gop}: window enabled but empty (size {width}x{height}, buffer {base:#x})"));
        }
        let offset = self.pair(win, DRAM_OFFSET_LOW, DRAM_OFFSET_LOW + 1);
        let row_bytes = pitch * format.bytes();
        let src = (offset % row_bytes / format.bytes(), offset / row_bytes);
        let mut at = (
            self.reg(main, PLANE_X) * PLANE_X_UNIT + self.reg(win, X_START),
            self.reg(main, PLANE_Y) + self.reg(win, Y_START),
        );
        // A second GOP on the same buffer, starting further right: the other half of a split screen. Its place is
        // taken from where its first column would fall in the first GOP's picture, at the first GOP's scale: the two
        // halves then meet without a seam (inferred; its own scaler numbers differ by the overlap).
        if let Some((first_base, first_scale)) = first
            && first_base == base
            && src.0 > 0
        {
            scale_x = first_scale;
            at.0 += u32::try_from(u64::from(src.0) * first_scale.0 / first_scale.1).unwrap_or(0);
        }
        let coefficient = match self.reg(win, ALPHA) & 0xff {
            0 => 255,
            v => v as u8,
        };
        let key = (self.reg(main, CTRL0) & KEY_ENABLE != 0).then(|| self.pair(main, KEY_LOW, KEY_HIGH) & 0x00ff_ffff);
        Ok(Layer {
            gop,
            format,
            base,
            src,
            size: (width, height),
            pitch,
            at,
            scale_x,
            scale_y,
            coefficient,
            pixel_alpha: ctrl & 0x4000 != 0,
            key,
        })
    }

    /// One line per enabled window.
    #[must_use]
    pub fn describe(&self) -> String {
        let mut out = String::new();
        for l in self.layers() {
            let _ = match l {
                Ok(l) => writeln!(
                    out,
                    "GOP{} {:?} buffer {:#x} from {},{} size {}x{} pitch {} at {},{} scale {}/{} x {}/{} alpha {}{} key {}",
                    l.gop,
                    l.format,
                    l.base,
                    l.src.0,
                    l.src.1,
                    l.size.0,
                    l.size.1,
                    l.pitch,
                    l.at.0,
                    l.at.1,
                    l.scale_x.0,
                    l.scale_x.1,
                    l.scale_y.0,
                    l.scale_y.1,
                    l.coefficient,
                    if l.pixel_alpha { " x pixel" } else { "" },
                    l.key.map_or_else(|| "off".to_owned(), |k| format!("{k:06x}")),
                ),
                Err(why) => writeln!(out, "{why}"),
            };
        }
        if out.is_empty() {
            out.push_str("no GOP window is enabled\n");
        }
        out
    }
}
