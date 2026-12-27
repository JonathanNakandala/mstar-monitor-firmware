//! Bounds-checked byte reads (a short buffer reads as zero) and hashing.

use sha2::{Digest, Sha256};
use std::fmt::Write as _;

/// The byte at `i`, 0 past the end.
#[must_use]
pub fn at(b: &[u8], i: usize) -> u8 {
    b.get(i).copied().unwrap_or(0)
}

/// Little-endian 16 bits at `i`.
#[must_use]
pub fn le16(b: &[u8], i: usize) -> u32 {
    u32::from(at(b, i)) | u32::from(at(b, i + 1)) << 8
}

/// Little-endian 32 bits at `i`.
#[must_use]
pub fn le32(b: &[u8], i: usize) -> u32 {
    le16(b, i) | le16(b, i + 2) << 16
}

/// Lower case hex SHA-256.
#[must_use]
pub fn sha256_hex(b: &[u8]) -> String {
    Sha256::digest(b).iter().fold(String::new(), |mut s, x| {
        let _ = write!(s, "{x:02x}");
        s
    })
}
