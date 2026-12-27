//! The partition table: entries of 11 bytes after a 14-byte header.

use crate::{ENTRY_SIZE, ImageError, MAX_TABLE_ENTRIES, TABLE_HEADER, TABLE_MAGIC};

/// One table entry.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Entry {
    /// Partition id.
    pub ident: u16,
    /// Flash offset.
    pub address: u32,
    /// Length in bytes.
    pub length: u32,
    /// Flags (bit 2: compressed).
    pub flags: u8,
}

fn bounds(data: &[u8], at: usize, size: usize) -> ImageError {
    ImageError::Bounds { size, at, len: data.len() }
}

fn slice(data: &[u8], at: usize, size: usize) -> Result<&[u8], ImageError> {
    let end = at.checked_add(size).ok_or_else(|| bounds(data, at, size))?;
    data.get(at..end).ok_or_else(|| bounds(data, at, size))
}

fn be16(b: &[u8], at: usize) -> u16 {
    b.get(at..at + 2).and_then(|s| <[u8; 2]>::try_from(s).ok()).map_or(0, u16::from_be_bytes)
}

fn be32(b: &[u8], at: usize) -> u32 {
    b.get(at..at + 4).and_then(|s| <[u8; 4]>::try_from(s).ok()).map_or(0, u32::from_be_bytes)
}

/// Decode 11 bytes (the callers have checked the length).
fn entry(b: &[u8]) -> Entry {
    Entry { ident: be16(b, 0), address: be32(b, 2), length: be32(b, 6), flags: b.get(10).copied().unwrap_or(0) }
}

/// The entries of the table at `table_at`, strictly: the count field and every entry must lie inside `data`.
///
/// # Errors
/// `Bounds` when the count or an entry leaves the buffer; `EmptyTable` for a count of zero.
pub fn parse_entries(data: &[u8], table_at: usize) -> Result<Vec<Entry>, ImageError> {
    let c = slice(data, table_at.saturating_add(12), 2)?;
    let count = usize::from(be16(c, 0));
    let mut out = Vec::new();
    for i in 0..count {
        let at = table_at.saturating_add(TABLE_HEADER + ENTRY_SIZE * i);
        out.push(entry(slice(data, at, ENTRY_SIZE)?));
    }
    if out.is_empty() {
        return Err(ImageError::EmptyTable);
    }
    Ok(out)
}

/// `true` when the table magic is at `at`.
#[must_use]
pub fn has_table_at(data: &[u8], at: usize) -> bool {
    at.checked_add(8).and_then(|e| data.get(at..e)) == Some(&TABLE_MAGIC[..])
}

/// The entries of the table at `at` as the emulator reads them: the count is capped at [`MAX_TABLE_ENTRIES`], a
/// truncated entry ends the list quietly, and a missing count reads as zero. `None` when the magic is not at `at`.
#[must_use]
pub fn entries_lenient(data: &[u8], at: usize) -> Option<Vec<Entry>> {
    if !has_table_at(data, at) {
        return None;
    }
    let count = usize::from(be16(data, at + 12)).min(MAX_TABLE_ENTRIES);
    let mut out = Vec::new();
    for i in 0..count {
        let e = at + TABLE_HEADER + ENTRY_SIZE * i;
        // id, address and length (10 bytes) are what the emulator needs; a cut-off flags byte reads as 0
        let Some(b) = data.get(e..(e + ENTRY_SIZE).min(data.len())).filter(|b| b.len() >= ENTRY_SIZE - 1) else {
            break;
        };
        out.push(entry(b));
    }
    Some(out)
}
