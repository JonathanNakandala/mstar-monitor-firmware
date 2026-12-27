//! Offline model of the OSD engine of the KTC M27P20P and GP27U (MST9U4 scaler OSD), fed with the MMIO stores of the firmware.
//! Ports, bank 0x101c (register handles): `0x66`/`0x67` data or address, `0x68` what the data port addresses, `0x6d` font
//! write mode, `0x04..0x0f` canvas size, font base and colour-depth boundaries. Bank 0x101d: one 0x20-byte block per window.
//! The grade of each rule is in its comment; the colour-attribute rules are inferred.

use super::{FIRST_HANDLE, MMIO, Write};
use std::collections::BTreeMap;

/// Cell width in pixels.
pub const CELL_W: usize = 12;
/// Cell height in pixels.
pub const CELL_H: usize = 18;
/// Windows.
pub const WINDOWS: usize = 8;
const FONT_WORDS: usize = 0x4000 * 3;
const CELLS: usize = 0x1_0000;
const PALETTE: usize = 256;

/// What the data port writes (`0x68`, low five bits).
pub mod sel {
    /// The address registers.
    pub const ADDRESS: u8 = 0;
    /// Cell glyph code (12 bits).
    pub const CODE: u8 = 1;
    /// Cell colour attribute.
    pub const ATTR: u8 = 2;
    /// Font memory, three bytes a word.
    pub const FONT: u8 = 3;
    /// Palette entry index.
    pub const PALETTE_AT: u8 = 0x0a;
    /// Second palette table (one byte an entry; seen all zero).
    pub const PALETTE_AUX: u8 = 0x0c;
    /// Palette colours, three bytes an entry.
    pub const PALETTE: u8 = 0x0d;
}

/// The engine's state.
pub struct Engine {
    sel: u8,
    addr: u16,
    code_hi: u8,
    word: [u8; 3],
    nbytes: usize,
    font_at: usize,
    pal_at: usize,
    aux_at: usize,
    /// Font memory in 24-bit words; a line is three words, the address is `line * 4 + word`.
    pub font: Vec<u32>,
    /// Which font words were written.
    pub font_set: Vec<bool>,
    /// Glyph code of each cell.
    pub code: Vec<u16>,
    /// Colour attribute of each cell.
    pub attr: Vec<u8>,
    /// Palette, bytes in the order written (taken as R, G, B).
    pub palette: Vec<[u8; 3]>,
    /// Registers of bank 0x101c.
    pub osd: [u8; 256],
    /// Registers of bank 0x101d.
    pub win: [u8; 512],
    /// Data writes to selectors this model does not know, per selector.
    pub unknown: BTreeMap<u8, u64>,
}

impl Default for Engine {
    fn default() -> Self {
        Self {
            sel: 0,
            addr: 0,
            code_hi: 0,
            word: [0; 3],
            nbytes: 0,
            font_at: 0,
            pal_at: 0,
            aux_at: 0,
            font: vec![0; FONT_WORDS],
            font_set: vec![false; FONT_WORDS],
            code: vec![0; CELLS],
            attr: vec![0; CELLS],
            palette: vec![[0; 3]; PALETTE],
            osd: [0; 256],
            win: [0; 512],
            unknown: BTreeMap::new(),
        }
    }
}

/// The register handle of an MMIO byte address.
#[must_use]
pub const fn handle(addr: u32) -> u32 {
    addr.wrapping_sub(MMIO).div_ceil(2)
}

impl Engine {
    /// Applies a capture in order.
    pub fn apply(&mut self, writes: &[Write]) {
        for w in writes {
            for (h, v) in w.bytes() {
                self.store(h, v);
            }
        }
    }

    /// Applies logged byte stores (offset from [`FIRST_HANDLE`], value) in order.
    pub fn apply_packed(&mut self, stores: &[(u16, u8)]) {
        for &(off, v) in stores {
            self.store(FIRST_HANDLE + u32::from(off), v);
        }
    }

    fn store(&mut self, h: u32, v: u8) {
        match h >> 8 {
            0x101c => self.port((h & 0xff) as u8, v),
            0x101d => self.win[(h & 0xff) as usize] = v,
            0x101e => self.win[256 + (h & 0xff) as usize] = v,
            _ => {}
        }
    }

    fn port(&mut self, reg: u8, v: u8) {
        self.osd[usize::from(reg)] = v;
        match reg {
            0x68 => {
                self.sel = v & 0x1f;
                self.nbytes = 0;
            }
            0x66 => self.data(v),
            0x67 => match self.sel {
                sel::ADDRESS => {
                    self.addr = (self.addr & 0x00ff) | (u16::from(v) << 8);
                    self.seek();
                }
                sel::CODE => self.code_hi = v & 0x0f,
                s => *self.unknown.entry(s).or_default() += 1,
            },
            _ => {}
        }
    }

    fn seek(&mut self) {
        self.font_at = usize::from(self.addr >> 2) * 3 + usize::from(self.addr & 3);
    }

    fn triple(&mut self, v: u8) -> Option<[u8; 3]> {
        self.word[self.nbytes] = v;
        self.nbytes += 1;
        (self.nbytes == 3).then(|| {
            self.nbytes = 0;
            self.word
        })
    }

    fn data(&mut self, v: u8) {
        let at = usize::from(self.addr);
        match self.sel {
            sel::ADDRESS => {
                self.addr = (self.addr & 0xff00) | u16::from(v);
                self.seek();
            }
            sel::CODE => {
                self.code[at] = (u16::from(self.code_hi) << 8) | u16::from(v);
                self.addr = self.addr.wrapping_add(1);
            }
            sel::ATTR => {
                self.attr[at] = v;
                self.addr = self.addr.wrapping_add(1);
            }
            sel::FONT => {
                if let Some([a, b, c]) = self.triple(v) {
                    if let Some(x) = self.font.get_mut(self.font_at) {
                        *x = u32::from_be_bytes([0, a, b, c]);
                        self.font_set[self.font_at] = true;
                    }
                    self.font_at += 1;
                }
            }
            sel::PALETTE_AT => {
                self.pal_at = usize::from(v);
                self.aux_at = usize::from(v);
            }
            sel::PALETTE => {
                if let Some(c) = self.triple(v) {
                    self.palette[self.pal_at % PALETTE] = c;
                    self.pal_at += 1;
                }
            }
            sel::PALETTE_AUX => self.aux_at += 1,
            s => *self.unknown.entry(s).or_default() += 1,
        }
    }
}
