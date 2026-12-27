//! Partition `0880` in a flash image: find it, inflate it, and put new content into a scratch copy.
//!
//! The partition is a raw DEFLATE stream, the decompressed size (`u32` LE), `BE EF`, zeros, and a CRC-16 in the last two
//! bytes. The loader looks for `BE EF` in the last 12 bytes. A replacement keeps the table, the length and that tail,
//! writes a shorter stream over the start, and recomputes the partition CRC-16. Nothing else changes: the trailer
//! CRC-32 and the signature are left as they were, so they no longer match and the flash tools refuse the result.

use crate::{Error, PARTITION, Result};
use mstar_checksums::crc16_partition;
use mstar_image::{Entry, locate};

/// Compressor level of `mscompress`.
const LEVEL: u32 = 9;
/// The loader looks for the `BE EF` marker in this many bytes at the end.
const MARKER_WINDOW: usize = 12;

/// The partition and what it holds.
#[derive(Debug)]
pub struct Logo {
    /// The table entry.
    pub entry: Entry,
    /// Decompressed content.
    pub content: Vec<u8>,
    /// Bytes of the compressed stream now in the image.
    pub stream_len: usize,
    /// Largest stream that fits without touching the size word and marker at the end.
    pub room: usize,
}

fn image(e: impl std::fmt::Display) -> Error {
    Error::Image(e.to_string())
}

fn span(entry: &Entry) -> std::ops::Range<usize> {
    entry.address as usize..entry.address as usize + entry.length as usize
}

/// Reads partition `0880`.
///
/// # Errors
/// No table, no such partition, a bad CRC-16 or a stream that does not inflate.
pub fn read(flash: &[u8]) -> Result<Logo> {
    let layout = locate(flash).map_err(image)?;
    let entry = layout.entries.into_iter().find(|e| e.ident == PARTITION).ok_or_else(|| image("no partition 0880"))?;
    let bytes = flash.get(span(&entry)).ok_or_else(|| image("partition 0880 is outside the image"))?;
    let (body, crc) = bytes.split_last_chunk::<2>().ok_or_else(|| image("partition 0880 is empty"))?;
    if crc16_partition(body) != u16::from_be_bytes(*crc) {
        return Err(image("partition 0880 has a wrong CRC-16"));
    }
    let (content, stream_len) = emu_deflate::inflate(bytes).map_err(|e| image(format!("inflate: {e:?}")))?;
    // The stock tail is the size word, the marker, then padding and the CRC.
    let from = bytes.len().saturating_sub(MARKER_WINDOW);
    let marker = bytes.get(from..).and_then(|t| t.windows(2).rposition(|w| w == [0xbe, 0xef]));
    let room = marker.and_then(|at| (from + at).checked_sub(4)).ok_or_else(|| image("no BE EF marker at the end"))?;
    let size = bytes.get(room..room + 4).and_then(|s| s.try_into().ok()).map(u32::from_le_bytes);
    if size.map(|s| s as usize) != Some(content.len()) || stream_len > room {
        return Err(image("the size word does not match the stream"));
    }
    Ok(Logo { entry, content, stream_len, room })
}

/// A copy of `flash` whose partition `0880` inflates to `content`, and the new stream length.
///
/// # Errors
/// Content of another length than the stock content, or a stream that does not fit.
pub fn replace(flash: &[u8], content: &[u8]) -> Result<(Vec<u8>, usize)> {
    let logo = read(flash)?;
    if content.len() != logo.content.len() {
        return Err(image("the content length must not change (the size word in the tail stays)"));
    }
    let stream = mstar_gzip133::compress(content, LEVEL).map_err(|e| image(format!("compress: {e}")))?;
    let room = logo.room;
    if stream.len() > room {
        return Err(Error::TooLarge { needed: stream.len(), room });
    }
    let mut out = flash.to_vec();
    let part = out.get_mut(span(&logo.entry)).ok_or_else(|| image("partition 0880 is outside the image"))?;
    part.get_mut(..stream.len()).ok_or_else(|| image("short partition"))?.copy_from_slice(&stream);
    let (body, crc) = part.split_last_chunk_mut::<2>().ok_or_else(|| image("partition 0880 is empty"))?;
    *crc = crc16_partition(body).to_be_bytes();
    let back = read(&out)?;
    if back.content != content {
        return Err(image("the rebuilt partition does not inflate to the new content"));
    }
    Ok((out, stream.len()))
}

/// Start of each 4 KB sector that differs.
#[must_use]
pub fn changed_sectors(a: &[u8], b: &[u8]) -> Vec<usize> {
    a.chunks(4096).zip(b.chunks(4096)).enumerate().filter(|(_, (x, y))| x != y).map(|(i, _)| i * 4096).collect()
}
