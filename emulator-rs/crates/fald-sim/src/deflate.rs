//! zlib streams without outside packages: a small LZ77 compressor with fixed Huffman codes, and the inflater of
//! `emu-deflate` (stored, fixed and dynamic blocks), so that PNGs written by other tools can be read.

use std::fmt;

mod inflate;
pub use inflate::inflate;

/// A malformed stream.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct FormatError(pub &'static str);

impl fmt::Display for FormatError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "format error: {}", self.0)
    }
}

impl std::error::Error for FormatError {}

const LEN_BASE: [u16; 29] =
    [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const LEN_EXTRA: [u8; 29] = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const DIST_BASE: [u16; 30] = [
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145,
    8193, 12289, 16385, 24577,
];
const DIST_EXTRA: [u8; 30] =
    [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];

/// Adler-32 checksum.
#[must_use]
pub fn adler32(data: &[u8]) -> u32 {
    let (mut a, mut b) = (1_u32, 0_u32);
    for chunk in data.chunks(5552) {
        for &v in chunk {
            a += u32::from(v);
            b += a;
        }
        a %= 65521;
        b %= 65521;
    }
    (b << 16) | a
}

struct BitWriter {
    out: Vec<u8>,
    acc: u64,
    n: u32,
}

impl BitWriter {
    fn put(&mut self, value: u32, bits: u32) {
        self.acc |= u64::from(value) << self.n;
        self.n += bits;
        while self.n >= 8 {
            self.out.push((self.acc & 0xFF) as u8);
            self.acc >>= 8;
            self.n -= 8;
        }
    }

    /// A Huffman code, most significant bit first.
    fn code(&mut self, code: u32, bits: u32) {
        self.put(code.reverse_bits() >> (32 - bits), bits);
    }

    fn literal(&mut self, sym: u32) {
        match sym {
            0..=143 => self.code(0x30 + sym, 8),
            144..=255 => self.code(0x190 + sym - 144, 9),
            256..=279 => self.code(sym - 256, 7),
            _ => self.code(0xC0 + sym - 280, 8),
        }
    }

    fn matched(&mut self, len: usize, dist: usize) {
        let li = LEN_BASE.iter().rposition(|&b| usize::from(b) <= len).unwrap_or(0);
        self.literal(257 + li as u32);
        self.put(
            (len - usize::from(LEN_BASE.get(li).copied().unwrap_or(3))) as u32,
            u32::from(LEN_EXTRA.get(li).copied().unwrap_or(0)),
        );
        let di = DIST_BASE.iter().rposition(|&b| usize::from(b) <= dist).unwrap_or(0);
        self.code(di as u32, 5);
        self.put(
            (dist - usize::from(DIST_BASE.get(di).copied().unwrap_or(1))) as u32,
            u32::from(DIST_EXTRA.get(di).copied().unwrap_or(0)),
        );
    }
}

/// A zlib stream (fixed Huffman, greedy LZ77 with one candidate per 3-byte hash).
#[must_use]
pub fn zlib_compress(data: &[u8]) -> Vec<u8> {
    let mut w = BitWriter { out: vec![0x78, 0x01], acc: 0, n: 0 };
    w.put(1, 1); // final block
    w.put(1, 2); // fixed Huffman
    let mut head = vec![usize::MAX; 1 << 15];
    let hash = |i: usize| -> usize {
        let b = |k: usize| usize::from(data.get(i + k).copied().unwrap_or(0));
        ((b(0) << 10) ^ (b(1) << 5) ^ b(2)) & 0x7FFF
    };
    let mut i = 0;
    while i < data.len() {
        let mut best = (0, 0);
        if i + 3 <= data.len() {
            let h = hash(i);
            let cand = head.get(h).copied().unwrap_or(usize::MAX);
            if cand != usize::MAX && i - cand <= 32768 {
                let len = data
                    .get(cand..)
                    .unwrap_or(&[])
                    .iter()
                    .zip(data.get(i..).unwrap_or(&[]))
                    .take(258)
                    .take_while(|(a, b)| a == b)
                    .count();
                if len >= 3 {
                    best = (len, i - cand);
                }
            }
            if let Some(slot) = head.get_mut(h) {
                *slot = i;
            }
        }
        if best.0 >= 3 {
            w.matched(best.0, best.1);
            for k in 1..best.0 {
                if i + k + 3 <= data.len() {
                    let h = hash(i + k);
                    if let Some(slot) = head.get_mut(h) {
                        *slot = i + k;
                    }
                }
            }
            i += best.0;
        } else {
            w.literal(u32::from(data.get(i).copied().unwrap_or(0)));
            i += 1;
        }
    }
    w.literal(256);
    w.put(0, 7); // flush
    w.out.extend_from_slice(&adler32(data).to_be_bytes());
    w.out
}

/// Inflate a zlib stream (header and Adler-32 checked).
///
/// # Errors
/// On a malformed stream or a checksum mismatch.
pub fn zlib_decompress(data: &[u8]) -> Result<Vec<u8>, FormatError> {
    let (head, rest) = data.split_at_checked(2).ok_or(FormatError("zlib header"))?;
    if head.first().is_none_or(|b| b & 0x0F != 8) || (u16::from(head[0]) * 256 + u16::from(head[1])) % 31 != 0 {
        return Err(FormatError("zlib header"));
    }
    let out = inflate(rest)?;
    let tail = data.get(data.len().saturating_sub(4)..).unwrap_or(&[]);
    if tail != adler32(&out).to_be_bytes() {
        return Err(FormatError("adler32 mismatch"));
    }
    Ok(out)
}
