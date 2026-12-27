//! What the engine's memory looks like on screen: canvas size, windows, glyphs, colours. The rules are the model's; the
//! report grades each one.

use super::engine::{CELL_H, CELL_W, Engine, WINDOWS};

const PALETTE: usize = 256;
const CELLS: usize = 0x1_0000;

/// One window as its registers describe it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Window {
    /// Window number.
    pub id: usize,
    /// Enable bit.
    pub on: bool,
    /// Left, top, right, bottom in OSD pixels.
    pub rect: [usize; 4],
    /// First cell in cell memory.
    pub base: usize,
    /// Cells a row.
    pub width: usize,
}

impl Window {
    /// Columns and rows of cells that the rectangle holds.
    #[must_use]
    pub const fn cells(&self) -> (usize, usize) {
        (self.rect[2].saturating_sub(self.rect[0]) / CELL_W, self.rect[3].saturating_sub(self.rect[1]) / CELL_H)
    }
}

/// A rendered frame.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Frame {
    /// Width in pixels.
    pub w: usize,
    /// Height.
    pub h: usize,
    /// RGBA, transparent where no window is.
    pub rgba: Vec<u8>,
}

impl Engine {
    fn osd16(&self, reg: usize) -> usize {
        usize::from(self.osd[reg]) | (usize::from(self.osd[reg + 1]) << 8)
    }

    /// The OSD canvas size (registers 0x04 and 0x06).
    #[must_use]
    pub fn canvas(&self) -> (usize, usize) {
        (self.osd16(0x04) & 0x1fff, self.osd16(0x06) & 0x1fff)
    }

    /// Font line of glyph code 0 (register 0x08).
    #[must_use]
    pub fn font_base(&self) -> usize {
        self.osd16(0x08) & 0x0fff
    }

    /// Colour depth (bits a pixel) of a glyph code: the boundaries are registers 0x0a and 0x0c.
    #[must_use]
    pub fn depth(&self, code: u16) -> usize {
        let code = usize::from(code);
        if code < (self.osd16(0x0a) & 0x3ff) {
            1
        } else if code < (self.osd16(0x0c) & 0x3ff) {
            2
        } else {
            3
        }
    }

    /// Window `id` from its register block.
    #[must_use]
    pub fn window(&self, id: usize) -> Window {
        let r = &self.win[(id % WINDOWS) * 0x20..];
        let h = |i: usize| usize::from(r[i]) | (usize::from(r[i + 1]) << 8);
        Window {
            id,
            on: r[0] & 1 != 0,
            rect: [h(4) & 0x1fff, h(6) & 0x1fff, h(8) & 0x1fff, h(10) & 0x1fff],
            base: h(0x10),
            width: usize::from(r[0x12]),
        }
    }

    /// The pixel values (palette-relative) of one glyph, row by row; `None` if any of its words was never written.
    #[must_use]
    pub fn glyph(&self, code: u16) -> Option<[[u8; CELL_W]; CELL_H]> {
        let bits = self.depth(code);
        let at = (self.font_base() + 3 * usize::from(code)) * 3;
        let words = CELL_W * CELL_H * bits / 24;
        if !self.font_set.get(at..at + words)?.iter().all(|&s| s) {
            return None;
        }
        // The words are one bit stream, most significant first, row after row; a pixel takes `bits` bits.
        let bit = |i: usize| ((self.font[at + i / 24] >> (23 - i % 24)) & 1) as u8;
        let mut g = [[0u8; CELL_W]; CELL_H];
        for (y, row) in g.iter_mut().enumerate() {
            for (x, p) in row.iter_mut().enumerate() {
                let first = (y * CELL_W + x) * bits;
                *p = (0..bits).fold(0, |v, k| (v << 1) | bit(first + k));
            }
        }
        Some(g)
    }

    /// The colour of pixel value `px` of a glyph of `depth` bits in a cell with attribute `attr` [I]: at 1 bit the high
    /// (set) or low (clear) nibble of the attribute picks one of the first 16 entries; at 2 and 3 bits the attribute is the
    /// first of the entries the glyph uses (the firmware's values are multiples of 4).
    #[must_use]
    pub fn colour(&self, depth: usize, attr: u8, px: u8) -> [u8; 3] {
        let a = usize::from(attr);
        let i = match (depth, px) {
            (1, 0) => a & 0x0f,
            (1, _) => a >> 4,
            _ => a + usize::from(px),
        };
        self.palette[i % PALETTE]
    }

    /// Draws every enabled window, window 1 first. Returns the frame and the number of cells whose glyph was never loaded
    /// (they are drawn magenta).
    #[must_use]
    pub fn render(&self) -> (Frame, usize) {
        let (w, h) = self.canvas();
        let mut f = Frame { w, h, rgba: vec![0; 4 * w * h] };
        let mut missing = 0;
        for id in 0..WINDOWS {
            let win = self.window(id);
            if !win.on {
                continue;
            }
            let (cols, rows) = win.cells();
            for r in 0..rows {
                for c in 0..cols {
                    let at = (win.base + r * win.width + c) % CELLS;
                    let (code, attr) = (self.code[at], self.attr[at]);
                    let depth = self.depth(code);
                    let glyph = self.glyph(code);
                    missing += usize::from(glyph.is_none());
                    for y in 0..CELL_H {
                        for x in 0..CELL_W {
                            let (px, py) = (win.rect[0] + c * CELL_W + x, win.rect[1] + r * CELL_H + y);
                            if px >= w || py >= h {
                                continue;
                            }
                            let rgb = glyph.map_or([255, 0, 255], |g| self.colour(depth, attr, g[y][x]));
                            f.rgba[4 * (py * w + px)..4 * (py * w + px) + 4]
                                .copy_from_slice(&[rgb[0], rgb[1], rgb[2], 255]);
                        }
                    }
                }
            }
        }
        (f, missing)
    }
}
