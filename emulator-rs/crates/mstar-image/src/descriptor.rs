//! The image descriptor: little-endian words naming the prefix, its load address and the CRC range.

use crate::ImageError;

/// `count` little-endian words at `at`.
///
/// # Errors
/// `Bounds` when they do not fit.
pub fn descriptor_words(data: &[u8], at: usize, count: usize) -> Result<Vec<u32>, ImageError> {
    let size = count * 4;
    let bounds = || ImageError::Bounds { size, at, len: data.len() };
    let end = at.checked_add(size).ok_or_else(bounds)?;
    let bytes = data.get(at..end).ok_or_else(bounds)?;
    Ok(bytes.as_chunks::<4>().0.iter().map(|c| u32::from_le_bytes(*c)).collect())
}

/// The first eight words of the descriptor (`fwtool.firmware.Descriptor`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Descriptor {
    /// +0x00 flash offset of the prefix.
    pub prefix: u32,
    /// +0x04 RAM address it is copied to.
    pub load: u32,
    /// +0x08 load + image length.
    pub load_end: u32,
    /// +0x0c flash end of the CRC range.
    pub end: u32,
    /// +0x14 CRC-32 of [prefix, end).
    pub crc: u32,
    /// +0x18 flash offset of a second descriptor, 0 in stock.
    pub second: u32,
    /// +0x1c second window.
    pub second_window: u32,
}

/// Parse the descriptor at `at`.
///
/// # Errors
/// `Bounds` when eight words do not fit.
pub fn parse_descriptor(data: &[u8], at: usize) -> Result<Descriptor, ImageError> {
    let w = descriptor_words(data, at, 8)?;
    let get = |i: usize| w.get(i).copied().unwrap_or(0);
    Ok(Descriptor {
        prefix: get(0),
        load: get(1),
        load_end: get(2),
        end: get(3),
        crc: get(5),
        second: get(6),
        second_window: get(7),
    })
}

/// The second-slot word (+0x18) of the descriptor at `at`, or `None` when it is outside the image.
#[must_use]
pub fn second_slot_word(data: &[u8], at: usize) -> Option<u32> {
    let start = at.checked_add(0x18)?;
    let b = data.get(start..start.checked_add(4)?)?;
    Some(u32::from_le_bytes(b.try_into().ok()?))
}
