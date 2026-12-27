//! The `MST\0` bitmap container: a header, a count at 0x40, `(width, height)` pairs, one format byte each, then the
//! pixel data, every bitmap padded with zeros to a multiple of 8 bytes.

use crate::{Error, Result};

const MAGIC: &[u8; 4] = b"MST\0";
/// Offset of the `u16` bitmap count.
const COUNT_AT: usize = 0x40;

/// Pixel format of one bitmap (the two that partition `0880` uses).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Format {
    /// Format byte 1: little-endian `u16`, one alpha bit.
    Argb1555,
    /// Format byte 4: bytes B, G, R, A.
    Argb8888,
}

impl Format {
    fn from_byte(b: u8) -> Result<Self> {
        match b {
            1 => Ok(Self::Argb1555),
            4 => Ok(Self::Argb8888),
            _ => Err(Error::Container("a pixel format other than ARGB1555 and ARGB8888")),
        }
    }

    fn byte(self) -> u8 {
        match self {
            Self::Argb1555 => 1,
            Self::Argb8888 => 4,
        }
    }

    /// Bytes per pixel.
    #[must_use]
    pub fn bpp(self) -> usize {
        match self {
            Self::Argb1555 => 2,
            Self::Argb8888 => 4,
        }
    }
}

/// One frame.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Bitmap {
    /// Width in pixels.
    pub width: u16,
    /// Height in pixels.
    pub height: u16,
    /// Pixel format.
    pub format: Format,
    /// `width * height * bpp` bytes, without the padding.
    pub data: Vec<u8>,
}

/// The whole partition content.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Container {
    /// The first 0x40 bytes, kept as they are (only the sizes are rewritten).
    head: Vec<u8>,
    /// The frames in table order.
    pub bitmaps: Vec<Bitmap>,
}

fn be16(d: &[u8], at: usize) -> Result<u16> {
    d.get(at..at + 2).and_then(|s| s.try_into().ok()).map(u16::from_be_bytes).ok_or(Error::Container("truncated"))
}

fn be32(d: &[u8], at: usize) -> Result<u32> {
    d.get(at..at + 4).and_then(|s| s.try_into().ok()).map(u32::from_be_bytes).ok_or(Error::Container("truncated"))
}

impl Container {
    /// Reads a container.
    ///
    /// # Errors
    /// A wrong magic, type, size or format, non-zero padding, or bytes left over.
    pub fn parse(d: &[u8]) -> Result<Self> {
        if d.get(..4) != Some(MAGIC) || be32(d, 12)? != 1 {
            return Err(Error::Container("not an MST bitmap container"));
        }
        let header = be32(d, 4)? as usize;
        let body = be32(d, 8)? as usize;
        let n = usize::from(be16(d, COUNT_AT)?);
        if header != COUNT_AT + 2 + 5 * n || header.checked_add(body) != Some(d.len()) {
            return Err(Error::Container("the header or body size does not match the content"));
        }
        let mut at = header;
        let mut bitmaps = Vec::with_capacity(n);
        for i in 0..n {
            let width = be16(d, COUNT_AT + 2 + 4 * i)?;
            let height = be16(d, COUNT_AT + 4 + 4 * i)?;
            let fmt = d.get(COUNT_AT + 2 + 4 * n + i).copied().ok_or(Error::Container("truncated"))?;
            let format = Format::from_byte(fmt)?;
            let size = usize::from(width) * usize::from(height) * format.bpp();
            let data = d.get(at..at + size).ok_or(Error::Container("a bitmap runs past the end"))?.to_vec();
            let next = at + size.next_multiple_of(8);
            if d.get(at + size..next).is_none_or(|p| p.iter().any(|&b| b != 0)) {
                return Err(Error::Container("non-zero padding"));
            }
            at = next;
            bitmaps.push(Bitmap { width, height, format, data });
        }
        if at != d.len() {
            return Err(Error::Container("bytes after the last bitmap"));
        }
        let head = d.get(..COUNT_AT).ok_or(Error::Container("truncated"))?.to_vec();
        Ok(Self { head, bitmaps })
    }

    /// The content bytes; `serialise(parse(x)) == x`.
    #[must_use]
    pub fn serialise(&self) -> Vec<u8> {
        let n = self.bitmaps.len();
        let header = COUNT_AT + 2 + 5 * n;
        let body: usize = self.bitmaps.iter().map(|b| b.data.len().next_multiple_of(8)).sum();
        let mut out = self.head.clone();
        if let Some(sizes) = out.get_mut(4..12) {
            let mut s = (header as u32).to_be_bytes().to_vec();
            s.extend_from_slice(&(body as u32).to_be_bytes());
            sizes.copy_from_slice(&s);
        }
        out.extend_from_slice(&(n as u16).to_be_bytes());
        for b in &self.bitmaps {
            out.extend_from_slice(&b.width.to_be_bytes());
            out.extend_from_slice(&b.height.to_be_bytes());
        }
        out.extend(self.bitmaps.iter().map(|b| b.format.byte()));
        for b in &self.bitmaps {
            out.extend_from_slice(&b.data);
            out.resize(out.len() + b.data.len().next_multiple_of(8) - b.data.len(), 0);
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Container {
        let mut head = vec![0u8; COUNT_AT];
        head[..4].copy_from_slice(MAGIC);
        head[15] = 1;
        let bitmaps = vec![
            Bitmap { width: 3, height: 1, format: Format::Argb1555, data: vec![1; 6] },
            Bitmap { width: 1, height: 1, format: Format::Argb8888, data: vec![2; 4] },
        ];
        Container { head, bitmaps }
    }

    #[test]
    fn round_trip_with_padding() {
        let bytes = sample().serialise();
        assert_eq!(bytes.len(), 0x40 + 2 + 10 + 16);
        let back = Container::parse(&bytes).unwrap();
        assert_eq!(back.bitmaps, sample().bitmaps);
        assert_eq!(back.serialise(), bytes);
    }

    #[test]
    fn damage_is_refused() {
        let mut bytes = sample().serialise();
        *bytes.last_mut().unwrap() = 1;
        assert!(Container::parse(&bytes).is_err());
        assert!(Container::parse(&bytes[..20]).is_err());
    }
}
