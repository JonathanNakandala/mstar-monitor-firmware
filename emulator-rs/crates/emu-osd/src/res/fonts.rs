//! tNoF bitmap fonts: 2 bits per pixel, rows big endian. Two glyph stores: a fixed stride (the Dell's
//! 0110 to 0122), or, with the header's seventh word 1, only the rows of each glyph's ink box, back to back (the Samsung's
//! 0110 to 0203). The header was first read in the chip vendor's menu library and holds for every font read here [C].

const TAG: u32 = 0x466F_4E74;

/// A parsed font. Empty (no glyphs) for the 128-byte partitions 0110 and 0120.
pub struct Font {
    /// Bits per pixel.
    pub bpp: usize,
    /// Cell width.
    pub width: usize,
    /// Cell height.
    pub height: usize,
    /// Ink box per glyph: x0, width, y0, height.
    pub bbox: Vec<[u8; 4]>,
    blocks: Vec<(u16, u16, u16)>,
    /// Glyph bytes per index.
    pub glyphs: Vec<Vec<u8>>,
    pitch: usize,
}

fn le32(d: &[u8], at: usize) -> Option<usize> {
    Some(u32::from_le_bytes(d.get(at..at + 4)?.try_into().ok()?) as usize)
}

fn le16(d: &[u8], at: usize) -> Option<u16> {
    Some(u16::from_le_bytes(d.get(at..at + 2)?.try_into().ok()?))
}

impl Font {
    /// Parses one font partition.
    ///
    /// # Errors
    /// A text naming the broken field. An ink-box row store must pass the release check of `tight.rs`.
    pub fn parse(d: &[u8]) -> Result<Self, String> {
        let bad = || "font: table out of range".to_owned();
        if le32(d, 0) != Some(TAG as usize) {
            return Err("font: not a tNoF font".into());
        }
        let h: Vec<usize> = (0..13).map(|i| le32(d, 4 * i).ok_or_else(bad)).collect::<Result<_, _>>()?;
        let (bpp, n, width, height, pitch, comp) = (h[1], h[2], h[3], h[4], h[5], h[6]);
        if n > 0 && comp == 1 {
            return super::tight::parse(d, &h);
        }
        if n > 0 && comp != 0 {
            return Err(format!("font: compression {comp} is not supported"));
        }
        let bbox = (0..n)
            .map(|i| d.get(h[7] + 4 * i..h[7] + 4 * i + 4).and_then(|b| <[u8; 4]>::try_from(b).ok()).ok_or_else(bad))
            .collect::<Result<_, _>>()?;
        let blocks = (0..h[9])
            .map(|i| {
                let at = h[8] + 6 * i;
                le16(d, at).zip(le16(d, at + 2)).zip(le16(d, at + 4)).map(|((a, b), c)| (a, b, c)).ok_or_else(bad)
            })
            .collect::<Result<_, _>>()?;
        let glyphs = (0..n)
            .map(|i| d.get(h[11] + i * h[10]..h[11] + (i + 1) * h[10]).map(<[u8]>::to_vec).ok_or_else(bad))
            .collect::<Result<_, _>>()?;
        Ok(Self { bpp, width, height, bbox, blocks, glyphs, pitch })
    }

    /// A font from glyphs already expanded to the full cell (`tight.rs`).
    pub(super) fn from_cells(
        (bpp, width, height, pitch): (usize, usize, usize, usize),
        bbox: Vec<[u8; 4]>,
        blocks: Vec<(u16, u16, u16)>,
        glyphs: Vec<Vec<u8>>,
    ) -> Self {
        Self { bpp, width, height, bbox, blocks, glyphs, pitch }
    }

    /// Glyph index of a code point, if the font has it.
    #[must_use]
    pub fn index(&self, code: u32) -> Option<usize> {
        let c = u16::try_from(code).ok()?;
        self.blocks
            .iter()
            .find(|(a, b, _)| (*a..=*b).contains(&c))
            .map(|(a, _, i)| usize::from(*i) + usize::from(c - *a))
    }

    /// Pixel value (0 to 2^bpp - 1) at (x, y) of glyph `idx`.
    #[must_use]
    pub fn pixel(&self, idx: usize, x: usize, y: usize) -> u8 {
        let bits = self.pitch * 8;
        let row_bytes = self.width.div_ceil(bits) * self.pitch * self.bpp;
        let Some(g) = self.glyphs.get(idx) else { return 0 };
        let bit = self.bpp * x;
        let Some(byte) = g.get(y * row_bytes + bit / 8) else { return 0 };
        // Rows are big endian words, so pixel x sits at bit (row_bits - bpp*(x+1)) of the row number: within a byte the
        // high pair is the first pixel (2 bpp).
        (byte >> (8 - self.bpp - bit % 8)) & ((1u8 << self.bpp) - 1)
    }
}
