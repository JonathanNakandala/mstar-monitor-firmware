//! A std-only animated GIF writer: 256-entry grey palette, LZW, looping.

use std::collections::HashMap;

struct Packer {
    out: Vec<u8>,
    acc: u32,
    n: u32,
}

impl Packer {
    fn put(&mut self, code: u16, size: u32) {
        self.acc |= u32::from(code) << self.n;
        self.n += size;
        while self.n >= 8 {
            self.out.push((self.acc & 0xFF) as u8);
            self.acc >>= 8;
            self.n -= 8;
        }
    }
}

/// LZW with minimum code size 8 (clear 256, end 257).
fn lzw(pixels: &[u8]) -> Vec<u8> {
    const CLEAR: u16 = 256;
    let mut p = Packer { out: Vec::new(), acc: 0, n: 0 };
    let mut dict: HashMap<(u16, u8), u16> = HashMap::new();
    let (mut next, mut size) = (258_u16, 9_u32);
    p.put(CLEAR, size);
    let mut iter = pixels.iter();
    let Some(&first) = iter.next() else {
        p.put(257, size);
        return p.out;
    };
    let mut cur = u16::from(first);
    for &k in iter {
        if let Some(&c) = dict.get(&(cur, k)) {
            cur = c;
            continue;
        }
        p.put(cur, size);
        dict.insert((cur, k), next);
        if u32::from(next) == 1 << size {
            size += 1;
        }
        next += 1;
        if next == 4096 {
            p.put(CLEAR, size);
            dict.clear();
            (next, size) = (258, 9);
        }
        cur = u16::from(k);
    }
    p.put(cur, size);
    p.put(257, size);
    if p.n > 0 {
        p.out.push((p.acc & 0xFF) as u8);
    }
    p.out
}

/// An animated grey GIF of equal-sized frames (`width * height` bytes each), `delay_cs` hundredths of a second
/// per frame. `None` for a size mismatch or no frames.
#[must_use]
pub fn encode(width: u16, height: u16, frames: &[Vec<u8>], delay_cs: u16) -> Option<Vec<u8>> {
    let mut grey = [[0_u8; 3]; 256];
    for (v, c) in (0..=255_u8).zip(&mut grey) {
        *c = [v; 3];
    }
    encode_indexed(width, height, frames, &grey, delay_cs)
}

/// As [`encode`], with the pixels as indices into `palette`.
#[must_use]
pub fn encode_indexed(
    width: u16,
    height: u16,
    frames: &[Vec<u8>],
    palette: &[[u8; 3]; 256],
    delay_cs: u16,
) -> Option<Vec<u8>> {
    let area = usize::from(width) * usize::from(height);
    if frames.is_empty() || area == 0 || frames.iter().any(|f| f.len() != area) {
        return None;
    }
    let mut out = b"GIF89a".to_vec();
    out.extend_from_slice(&width.to_le_bytes());
    out.extend_from_slice(&height.to_le_bytes());
    out.extend_from_slice(&[0xF7, 0, 0]); // global palette of 256, 8 bits
    out.extend_from_slice(palette.as_flattened());
    out.extend_from_slice(&[0x21, 0xFF, 0x0B]);
    out.extend_from_slice(b"NETSCAPE2.0");
    out.extend_from_slice(&[3, 1, 0, 0, 0]); // loop forever
    for f in frames {
        out.extend_from_slice(&[0x21, 0xF9, 4, 0]);
        out.extend_from_slice(&delay_cs.to_le_bytes());
        out.extend_from_slice(&[0, 0]);
        out.push(0x2C);
        out.extend_from_slice(&[0, 0, 0, 0]);
        out.extend_from_slice(&width.to_le_bytes());
        out.extend_from_slice(&height.to_le_bytes());
        out.extend_from_slice(&[0, 8]);
        for block in lzw(f).chunks(255) {
            out.push(block.len() as u8);
            out.extend_from_slice(block);
        }
        out.push(0);
    }
    out.push(0x3B);
    Some(out)
}
