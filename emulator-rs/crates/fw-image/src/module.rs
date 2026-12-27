//! The free-flash module: header, packer and checks (`fwtool/module.py`, mirrors `loader/stub.s`).

use fw_layout::SECTOR;

use crate::{Error, bytes};

/// Header magic.
pub const MAGIC: [u8; 4] = *b"AEMD";
/// Header length.
pub const HEADER: usize = 32;
/// Load address of the body in RAM.
pub const LOAD: u32 = 0x53_24F0 + 0x30;
/// One flash sector minus the header.
pub const MAX_BODY: usize = SECTOR as usize - HEADER;

/// The parsed header.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Header {
    /// Application build id.
    pub build_id: u32,
    /// Load address.
    pub load: u32,
    /// Body length.
    pub length: u32,
    /// Entry offset.
    pub entry: u32,
}

/// zlib CRC-32 (reflected, 0xEDB88320).
#[must_use]
pub fn crc32(data: &[u8]) -> u32 {
    !data.iter().fold(!0u32, |crc, &byte| {
        (0..8).fold(crc ^ u32::from(byte), |c, _| (c >> 1) ^ (0xEDB8_8320 & (c & 1).wrapping_neg()))
    })
}

/// Identifies the application a module's addresses belong to.
#[must_use]
pub fn build_id(app: &[u8]) -> u32 {
    crc32(app)
}

/// Header plus body.
///
/// # Errors
/// `Header` for a length or entry out of range.
pub fn pack(body: &[u8], app_build_id: u32, entry: u32) -> Result<Vec<u8>, Error> {
    if body.is_empty() || body.len() > MAX_BODY {
        return Err(Error::Header("length out of range".to_owned()));
    }
    if entry as usize >= body.len() {
        return Err(Error::Header("entry is outside the body".to_owned()));
    }
    let mut rest = Vec::with_capacity(24 + body.len());
    for word in [app_build_id, LOAD, body.len() as u32, entry] {
        rest.extend_from_slice(&word.to_le_bytes());
    }
    rest.extend_from_slice(&[0; 8]);
    rest.extend_from_slice(body);
    let mut out = MAGIC.to_vec();
    out.extend_from_slice(&crc32(&rest).to_le_bytes());
    out.extend_from_slice(&rest);
    Ok(out)
}

fn fail<T>(why: &str) -> Result<T, Error> {
    Err(Error::Module(why.to_owned()))
}

/// The checks the loader makes, in the same order.
///
/// # Errors
/// `Module` where the loader would skip.
pub fn unpack(data: &[u8], app_build_id: u32) -> Result<(Header, &[u8]), Error> {
    if data.len() < HEADER || !data.starts_with(&MAGIC) {
        return fail("no module header");
    }
    let [crc, found_id, load, length, entry] = [4, 8, 12, 16, 20].map(|at| bytes::le32(data, at).unwrap_or_default());
    if found_id != app_build_id {
        return fail("built for another application");
    }
    if load != LOAD {
        return fail("wrong load address");
    }
    if length == 0 || length as usize > MAX_BODY {
        return fail("bad length");
    }
    if entry >= length {
        return fail("entry outside the body");
    }
    let end = HEADER as i64 + i64::from(length);
    if crc32(bytes::slice(data, 8, end)) != crc {
        return fail("CRC mismatch");
    }
    Ok((Header { build_id: found_id, load, length, entry }, bytes::slice(data, HEADER as i64, end)))
}

/// `image` with the module at `area` replaced; `None` erases the header sector.
///
/// # Errors
/// `Module` for another address, a second slot in the way, or a module over one sector.
pub fn install(image: &[u8], packed: Option<&[u8]>, area: i64) -> Result<Vec<u8>, Error> {
    if !fw_layout::MODULE_AREAS.contains(&area) {
        return Err(Error::Module(format!("{area:#x} is not a module area")));
    }
    let at = fw_layout::SLOT_MAGIC_AT;
    if area == fw_layout::MODULE_AREA && bytes::slice(image, at, at + 4) == fw_layout::SECOND_MAGIC.to_le_bytes() {
        return fail("the image holds a second slot, which covers the module sector");
    }
    if packed.is_some_and(|p| p.len() > SECTOR as usize) {
        return fail("the module does not fit in one sector");
    }
    let mut sector = packed.unwrap_or_default().to_vec();
    sector.resize(SECTOR as usize, 0xFF);
    let mut out = image.to_vec();
    bytes::assign(&mut out, area, area + SECTOR, &sector);
    Ok(out)
}
