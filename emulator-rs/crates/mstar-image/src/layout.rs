//! Locating the descriptor and the table of one image: the first half of `mstarfw`'s `parse_image`.

use crate::{
    Entry, ImageError, PREFIX_LENGTH, TABLE_OFFSET_IN_PREFIX, descriptor_words, find_descriptor, find_table,
    parse_entries,
};

/// Where the structures of an image are and what they say (no partition content is read).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Layout {
    /// Offset of the partition table magic.
    pub table_at: usize,
    /// Flash offset of the prefix (`table_at - 0x2000`).
    pub prefix: usize,
    /// Offset of the descriptor.
    pub descriptor_at: usize,
    /// The first twelve descriptor words.
    pub desc: [u32; 12],
    /// The table entries.
    pub entries: Vec<Entry>,
}

/// Find the table, derive the prefix, find and read the descriptor, check its end field, read the entries.
/// The order of the checks, and so the error reported for a damaged image, is the Python reference's.
///
/// # Errors
/// Any [`ImageError`].
pub fn locate(data: &[u8]) -> Result<Layout, ImageError> {
    let table_at = find_table(data)?;
    let prefix = table_at.checked_sub(TABLE_OFFSET_IN_PREFIX).ok_or(ImageError::TableTooClose)?;
    let descriptor_at = find_descriptor(data, prefix)?;
    let words = descriptor_words(data, descriptor_at, 12)?;
    let desc = <[u32; 12]>::try_from(words.as_slice()).map_err(|_| ImageError::Bounds {
        size: 48,
        at: descriptor_at,
        len: data.len(),
    })?;
    let end = desc.get(3).copied().unwrap_or(0) as usize;
    if end <= prefix + PREFIX_LENGTH || end > data.len() {
        return Err(ImageError::EndOutOfRange);
    }
    let entries = parse_entries(data, table_at)?;
    Ok(Layout { table_at, prefix, descriptor_at, desc, entries })
}
