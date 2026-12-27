//! Bitmap container (partition 0810): header big endian, then pixels back to back. The layout
//! was first read in the chip vendor's menu library and holds for every image read here [C].

/// Alignment of each bitmap's start, counted from the end of the 0810 header [I]: every bitmap is padded to a multiple
/// of 8 bytes (sizes such as 14 x 13 x 2 = 364 leave 4 pad bytes). With the pads the sizes add up to the partition's data
/// length exactly (2,850,680 bytes, all 169 bitmaps); reading them back to back drifts by 4 bytes at each odd-sized bitmap,
/// which showed as a few wrong pixels at the first and last row of icons and the Dell logo (the stray dots). The same
/// rule holds for the UP3218K's 0811 (sizes add up to the data exactly, both images) and for 0817 of the released KTC, GP27U and
/// Dough images (20 bitmaps, two with a 4-byte remainder, exact sum at 8), so every container the renderer reads uses it;
/// [`BitmapBin::parse`] (back to back) stays for the classifier of `emu-osd-discover`, whose synthetic containers are unpadded.
pub(super) const DELL_ALIGN: usize = 8;

/// A decoded bitmap: RGBA bytes, 4 per pixel (alpha 0 or 255 for ARGB1555).
pub struct Rgba {
    /// Width in pixels.
    pub w: usize,
    /// Height in pixels.
    pub h: usize,
    /// Pixel bytes.
    pub px: Vec<u8>,
}

/// The parsed container: the raw images of the formats it was parsed for (others are kept as `None`).
pub struct BitmapBin {
    images: Vec<Option<Image>>,
}

/// Width, height, format byte, pixel bytes.
type Image = (usize, usize, u8, Vec<u8>);

fn be16(d: &[u8], at: usize) -> Option<usize> {
    Some(usize::from(u16::from_be_bytes(d.get(at..at + 2)?.try_into().ok()?)))
}

fn be32(d: &[u8], at: usize) -> Option<usize> {
    Some(u32::from_be_bytes(d.get(at..at + 4)?.try_into().ok()?) as usize)
}

impl BitmapBin {
    /// Parses a decompressed bitmap container whose pixels start right after the header.
    ///
    /// # Errors
    /// A text naming the broken field.
    pub fn parse(d: &[u8]) -> Result<Self, String> {
        Self::parse_aligned(d, 1)
    }

    /// Parses a decompressed 0810 of the Dell: each bitmap starts at a multiple of `align` bytes from the header's end
    /// (`DELL_ALIGN`).
    ///
    /// # Errors
    /// A text naming the broken field.
    pub fn parse_aligned(d: &[u8], align: usize) -> Result<Self, String> {
        Self::parse_formats(d, align, &[1])
    }

    /// As [`Self::parse_aligned`] keeping also ARGB4444 (2) and ARGB8888 (4): the Samsung's 0816.
    ///
    /// # Errors
    /// A text naming the broken field.
    pub fn parse_all(d: &[u8], align: usize) -> Result<Self, String> {
        Self::parse_formats(d, align, &[1, 2, 4])
    }

    fn parse_formats(d: &[u8], align: usize, keep: &[u8]) -> Result<Self, String> {
        let bad = || "bitmap container: header out of range".to_owned();
        if d.get(..4) != Some(b"MST\0") {
            return Err("bitmap container: no MST magic".into());
        }
        let hsize = be32(d, 4).ok_or_else(bad)?;
        let n = be16(d, 0x40).ok_or_else(bad)?;
        if hsize != 0x42 + 5 * n {
            return Err(format!("bitmap container: header size {hsize:#x} is not {:#x}", 0x42 + 5 * n));
        }
        let mut off = hsize;
        let mut images = Vec::with_capacity(n);
        for i in 0..n {
            let (w, h) = (be16(d, 0x42 + 4 * i).ok_or_else(bad)?, be16(d, 0x44 + 4 * i).ok_or_else(bad)?);
            let fmt = *d.get(0x42 + 4 * n + i).ok_or_else(bad)?;
            let bpp = match fmt {
                1 | 2 => 2,
                3 => 1,
                4 => 4,
                _ => return Err(format!("bitmap container: format {fmt}")),
            };
            let size = w * h * bpp;
            let data = d.get(off..off + size).ok_or_else(bad)?;
            images.push(keep.contains(&fmt).then(|| (w, h, fmt, data.to_vec())));
            off += size.div_ceil(align) * align;
        }
        Ok(Self { images })
    }

    /// Number of bitmaps.
    #[must_use]
    pub fn len(&self) -> usize {
        self.images.len()
    }

    /// True if there are none.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.images.is_empty()
    }

    /// Bitmap `index` as RGBA (channels widened by replication; ARGB1555 alpha is the top bit), or `None` for an index
    /// out of range or a format the container was not parsed for.
    #[must_use]
    pub fn rgba(&self, index: usize) -> Option<Rgba> {
        let (w, h, fmt, d) = self.images.get(index)?.as_ref()?;
        let mut px = vec![0u8; 4 * w * h];
        if *fmt == 4 {
            for (o, p) in px.chunks_exact_mut(4).zip(d.chunks_exact(4)) {
                o.copy_from_slice(&[p[2], p[1], p[0], p[3]]);
            }
            return Some(Rgba { w: *w, h: *h, px });
        }
        for (o, p) in px.chunks_exact_mut(4).zip(d.chunks_exact(2)) {
            let v = u16::from_le_bytes([p[0], p[1]]);
            if *fmt == 2 {
                let c = |s: u32| (v >> s & 15) as u8 * 17;
                o.copy_from_slice(&[c(8), c(4), c(0), c(12)]);
            } else if v >> 15 != 0 {
                let c = |s: u32| {
                    let c = (v >> s & 31) as u8;
                    (c << 3) | (c >> 2)
                };
                o.copy_from_slice(&[c(10), c(5), c(0), 255]);
            }
        }
        Some(Rgba { w: *w, h: *h, px })
    }
}
