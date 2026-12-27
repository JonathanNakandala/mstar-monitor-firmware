//! The 16-bit and 8-bit bitmap formats to and from RGBA (format 4 is a byte shuffle Python already does quickly).

#![allow(clippy::many_single_char_names)] // indices and colour channels

/// Bitmap format byte.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Format {
    /// 1
    Argb1555,
    /// 2
    Argb4444,
    /// 3
    I8,
}

impl Format {
    /// The format of the container's byte; `None` for the ones not handled here.
    #[must_use]
    pub fn from_byte(b: u8) -> Option<Self> {
        match b {
            1 => Some(Self::Argb1555),
            2 => Some(Self::Argb4444),
            3 => Some(Self::I8),
            _ => None,
        }
    }
}

fn from_1555(c: [u8; 2]) -> [u8; 4] {
    let v = u16::from_le_bytes(c);
    let five = |s: u16| (u32::from(v >> s & 31) * 255 / 31) as u8;
    [five(10), five(5), five(0), if v >> 15 != 0 { 255 } else { 0 }]
}

fn from_4444(c: [u8; 2]) -> [u8; 4] {
    let v = u16::from_le_bytes(c);
    let four = |s: u16| (v >> s & 15) as u8 * 17;
    [four(8), four(4), four(0), four(12)]
}

/// Pixels to RGBA. A trailing odd byte of a 16-bit format is ignored.
#[must_use]
pub fn to_rgba(format: Format, data: &[u8]) -> Vec<u8> {
    let words = data.as_chunks::<2>().0;
    match format {
        Format::Argb1555 => words.iter().flat_map(|&c| from_1555(c)).collect(),
        Format::Argb4444 => words.iter().flat_map(|&c| from_4444(c)).collect(),
        Format::I8 => data.iter().flat_map(|&v| [v, v, v, 255]).collect(),
    }
}

/// RGBA to pixels (whole 4-byte pixels only).
#[must_use]
pub fn from_rgba(format: Format, rgba: &[u8]) -> Vec<u8> {
    let pixels = rgba.as_chunks::<4>().0;
    let wide = |p: [u8; 4]| p.map(u32::from);
    match format {
        Format::Argb1555 => pixels
            .iter()
            .flat_map(|&p| {
                let [r, g, b, a] = wide(p);
                let five = |c: u32| (c * 31 + 127) / 255;
                let v = u32::from(a >= 128) << 15 | five(r) << 10 | five(g) << 5 | five(b);
                (v as u16).to_le_bytes()
            })
            .collect(),
        Format::Argb4444 => pixels
            .iter()
            .flat_map(|&p| {
                let [r, g, b, a] = wide(p);
                let four = |c: u32| (c + 8) / 17;
                let v = four(a) << 12 | four(r) << 8 | four(g) << 4 | four(b);
                (v as u16).to_le_bytes()
            })
            .collect(),
        Format::I8 => pixels
            .iter()
            .map(|&p| {
                let [r, g, b, _] = wide(p);
                ((r * 299 + g * 587 + b * 114) / 1000) as u8
            })
            .collect(),
    }
}
