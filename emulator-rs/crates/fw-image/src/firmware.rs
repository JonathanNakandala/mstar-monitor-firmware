//! Descriptor, partition table, deflate streams (`fwtool/firmware.py`).

use fw_layout::Layout;

use crate::{Error, bytes};

/// Most output of one stream. Python has no cap; refusing more is stricter (the application is a few MB).
pub const INFLATE_LIMIT: usize = 64 << 20;

const TABLE_MAGIC: [u8; 8] = [0x54, 0x45, 0x4c, 0x09, 0x58, 0x33, 0x69, 0x00];

/// The descriptor at a flash offset.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Descriptor {
    /// +0x00 flash offset of the prefix.
    pub prefix: u32,
    /// +0x04 RAM load address.
    pub load: u32,
    /// +0x08 load + image length.
    pub load_end: u32,
    /// +0x0c flash end of the CRC range.
    pub end: u32,
    /// +0x14.
    pub crc: u32,
    /// +0x18 flash offset of a second descriptor.
    pub second: u32,
    /// +0x1c.
    pub second_window: u32,
}

impl Descriptor {
    /// Read the eight words at `offset`.
    ///
    /// # Errors
    /// [`Error::Short`] when they do not fit.
    pub fn at(image: &[u8], offset: i64) -> Result<Self, Error> {
        let at = usize::try_from(offset).map_err(|_| Error::Short)?;
        let words = mstar_image::descriptor_words(image, at, 8).map_err(|_| Error::Short)?;
        match words.as_slice() {
            &[prefix, load, load_end, end, _, crc, second, second_window] => {
                Ok(Self { prefix, load, load_end, end, crc, second, second_window })
            }
            _ => Err(Error::Short),
        }
    }
}

/// One partition table entry.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Partition {
    /// Id.
    pub id: u16,
    /// Flash offset.
    pub address: u32,
    /// Length.
    pub length: u32,
    /// Flag bit 2.
    pub compressed: bool,
}

/// The partitions in table order; a repeated id keeps its first place and its last value, as a `dict` does.
///
/// # Errors
/// `ImageError` without the magic, [`Error::Short`] for a table that runs off the image.
pub fn partitions(image: &[u8], layout: &Layout) -> Result<Vec<Partition>, Error> {
    let base = layout.policy.table_at;
    if bytes::slice(image, base, base.saturating_add(8)) != TABLE_MAGIC {
        return Err(Error::Image("partition table magic not found".to_owned()));
    }
    let count = u16::from_be_bytes(bytes::take(image, base.saturating_add(12))?);
    if count == 0 {
        return Ok(Vec::new());
    }
    let at = usize::try_from(base).map_err(|_| Error::Short)?;
    let mut found: Vec<Partition> = Vec::new();
    for e in mstar_image::parse_entries(image, at).map_err(|_| Error::Short)? {
        let p = Partition { id: e.ident, address: e.address, length: e.length, compressed: e.flags & 4 != 0 };
        match found.iter_mut().find(|q| q.id == p.id) {
            Some(q) => *q = p,
            None => found.push(p),
        }
    }
    Ok(found)
}

/// A raw deflate stream in flash.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Stream {
    /// Flash offset.
    pub start: i64,
    /// Compressed bytes consumed.
    pub length: usize,
    /// Content.
    pub data: Vec<u8>,
}

/// `(content, compressed bytes consumed)`.
///
/// # Errors
/// `ImageError`; the text after "inflate failed: " is not zlib's.
pub fn inflate(data: &[u8]) -> Result<(Vec<u8>, usize), Error> {
    emu_deflate::inflate_zlib(data, INFLATE_LIMIT).map_err(|e| {
        Error::Image(match e {
            emu_deflate::InflateError::Truncated => "inflate did not reach the end of the stream".to_owned(),
            emu_deflate::InflateError::Invalid(why) => format!("inflate failed: {why}"),
        })
    })
}

/// The application: stored in `[prefix + 0x3800, prefix + length - 6)`, then u32 size and u16.
///
/// # Errors
/// As the Python `app_stream`.
pub fn app_stream(image: &[u8], layout: &Layout) -> Result<Stream, Error> {
    let desc = Descriptor::at(image, layout.policy.descriptor_at)?;
    let prefix = i64::from(desc.prefix);
    let start = prefix + fw_layout::PREFIX_LENGTH as i64;
    let end = prefix + i64::from(bytes::le32(image, prefix + fw_layout::IMAGE_LENGTH_AT as i64)?) - 6;
    let (data, used) = inflate(bytes::slice(image, start, end))?;
    if data.len() as u64 != u64::from(bytes::le32(image, end)?) {
        return Err(Error::Image("application size field does not match the inflated length".to_owned()));
    }
    Ok(Stream { start, length: used, data })
}

/// A compressed partition's content.
///
/// # Errors
/// `ImageError` when it is not compressed or does not inflate.
pub fn partition_stream(image: &[u8], part: &Partition) -> Result<Stream, Error> {
    if !part.compressed {
        return Err(Error::Image(format!("partition {:04x} is not compressed", part.id)));
    }
    let start = i64::from(part.address);
    let (data, used) = inflate(bytes::slice(image, start, start + i64::from(part.length)))?;
    Ok(Stream { start, length: used, data })
}
