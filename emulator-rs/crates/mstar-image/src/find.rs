//! Finding the table and the descriptor in an image.

use crate::{ImageError, LOAD_ADDRESSES, TABLE_MAGIC};

/// Offset of the first partition table magic (`bytes.find`), or [`ImageError::TableNotFound`].
///
/// # Errors
/// `TableNotFound` when the magic does not occur.
pub fn find_table(data: &[u8]) -> Result<usize, ImageError> {
    let [first, rest @ ..] = TABLE_MAGIC;
    let mut from = 0;
    while let Some(i) = data.get(from..).and_then(|t| t.iter().position(|b| *b == first)) {
        let at = from + i;
        if data.get(at + 1..at + 8) == Some(&rest[..]) {
            return Ok(at);
        }
        from = at + 1;
    }
    Err(ImageError::TableNotFound)
}

/// Offset of the descriptor: the first 4-aligned `prefix, load` word pair (little-endian) that ends at or before
/// `prefix`, trying the known load addresses ([`LOAD_ADDRESSES`]) in order, so an image that has the default
/// 0x200000 pair is found exactly as before and the other addresses are only tried when it has none.
///
/// # Errors
/// `DescriptorNotFound` when there is none.
pub fn find_descriptor(data: &[u8], prefix: usize) -> Result<usize, ImageError> {
    LOAD_ADDRESSES
        .iter()
        .find_map(|load| find_descriptor_at(data, prefix, *load).ok())
        .ok_or(ImageError::DescriptorNotFound)
}

/// Offset of the first 4-aligned `prefix, load` word pair (little-endian) that ends at or before `prefix`, for one
/// given load address ([`crate::LOAD_ADDRESS`] is the default of [`find_descriptor`]).
///
/// # Errors
/// `DescriptorNotFound` when there is none.
pub fn find_descriptor_at(data: &[u8], prefix: usize, load: u32) -> Result<usize, ImageError> {
    let mut pattern = [0u8; 8];
    // The Python packs with `<II`: a prefix that does not fit 32 bits cannot be an image prefix.
    let p = u32::try_from(prefix).map_err(|_| ImageError::DescriptorNotFound)?;
    pattern[..4].copy_from_slice(&p.to_le_bytes());
    pattern[4..].copy_from_slice(&load.to_le_bytes());
    let window = data.get(..prefix.min(data.len())).unwrap_or(data);
    let mut at = 0;
    while let Some(i) = window.get(at..).and_then(|t| t.windows(8).position(|w| w == pattern)) {
        let hit = at + i;
        if hit % 4 == 0 {
            return Ok(hit);
        }
        at = hit + 1;
    }
    Err(ImageError::DescriptorNotFound)
}
