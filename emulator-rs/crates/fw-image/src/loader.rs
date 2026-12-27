//! The boot loader's checks (`fwtool/loader_emu.py`, transcribed from the loader listing).

use fw_layout::Layout;
use mstar_checksums::{crc16_partition, crc32_boot};

use crate::{Descriptor, Error, bytes, inflate, partitions};

const BASE_WINDOW: i64 = 0x2_0000;

/// What the loader would run.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BootResult {
    /// `"primary"` or `"second"`.
    pub slot: &'static str,
    /// The prefix.
    pub prefix: Vec<u8>,
    /// The inflated application.
    pub app: Vec<u8>,
    /// Why the second slot was not used, or empty.
    pub reason: &'static str,
}

/// Every test that sends the loader to the primary descriptor: the outer error is a short read, the inner one
/// the reason for not using the second slot.
fn second_slot(image: &[u8], primary: &Descriptor) -> Result<Result<Descriptor, &'static str>, Error> {
    let len = image.len() as i64;
    let second = i64::from(primary.second);
    if second + 32 > len {
        return Ok(Err("second descriptor outside the chip"));
    }
    let desc = Descriptor::at(image, second)?;
    let p = i64::from(desc.prefix);
    if p < BASE_WINDOW {
        return Ok(Err("prefix below 0x20000"));
    }
    let mut window = 0x40_0000;
    if primary.second_window == 0 {
        if p + 0x200C > len {
            return Ok(Err("prefix outside the chip"));
        }
        window = i64::from(bytes::be_int(image, p + 0x2008, p + 0x200C));
    }
    if p >= BASE_WINDOW + window {
        return Ok(Err("prefix beyond the window"));
    }
    if !(BASE_WINDOW..BASE_WINDOW + window).contains(&i64::from(desc.end)) {
        return Ok(Err("end outside the window"));
    }
    if p + fw_layout::PREFIX_LENGTH as i64 > len {
        return Ok(Err("prefix outside the chip"));
    }
    let pointer = i64::from(bytes::le32(image, p + fw_layout::SECOND_MAGIC_POINTER_AT as i64)?);
    if pointer + 4 > len || bytes::le32(image, pointer)? != fw_layout::SECOND_MAGIC {
        return Ok(Err("second-slot magic missing"));
    }
    if bytes::le32(image, p + fw_layout::INFO_MAGIC_AT as i64)? != fw_layout::INFO_MAGIC {
        return Ok(Err("image info magic missing"));
    }
    Ok(Ok(desc))
}

fn marker(image: &[u8], prefix: i64) -> bool {
    let at = prefix + fw_layout::MARKER_AT as i64;
    bytes::slice(image, at, at + 3) == fw_layout::MARKER
}

fn would_not(why: impl Into<String>) -> Error {
    Error::WouldNotBoot(why.into())
}

/// Emulate the loader's choice of slot and its checks.
///
/// # Errors
/// `WouldNotBoot` or `Short`.
pub fn boot(image: &[u8], layout: &Layout) -> Result<BootResult, Error> {
    let primary = Descriptor::at(image, layout.policy.descriptor_at)?;
    let second = second_slot(image, &primary)?;
    let (mut slot, mut desc, mut reason) = match second {
        Ok(desc) => ("second", desc, ""),
        Err(why) => ("primary", primary, why),
    };
    // On a CRC mismatch the loader reloads the primary descriptor and tries again, for ever.
    let mut good = false;
    for _ in 0..2 {
        if !marker(image, i64::from(desc.prefix)) {
            return Err(would_not("marker missing (the loader's other path is not emulated)"));
        }
        if crc32_boot(bytes::slice(image, i64::from(desc.prefix), i64::from(desc.end))) == desc.crc {
            good = true;
            break;
        }
        if slot == "second" {
            reason = "second-slot CRC mismatch";
        }
        (slot, desc) = ("primary", primary);
    }
    if !good {
        return Err(would_not("CRC mismatch: the loader loops for ever"));
    }
    let prefix = i64::from(desc.prefix);
    let length = i64::from(bytes::le32(image, prefix + fw_layout::IMAGE_LENGTH_AT as i64)?);
    if i64::from(desc.load_end) - i64::from(desc.load) != length {
        return Err(would_not("descriptor length and image info length disagree"));
    }
    let start = prefix + fw_layout::PREFIX_LENGTH as i64;
    let app = match inflate(bytes::slice(image, start, prefix + length - 6)) {
        Ok((app, _)) => app,
        Err(e) => return Err(would_not(e.to_string())),
    };
    if app.len() as u64 != u64::from(bytes::le32(image, prefix + length - 6)?) {
        return Err(would_not("inflated length differs from the size field"));
    }
    Ok(BootResult { slot, prefix: bytes::slice(image, prefix, start).to_vec(), app, reason })
}

/// Checks the loader does not make and the application may: partition streams and CRC-16, and the trailer CRC-32.
///
/// # Errors
/// `WouldNotBoot`, `ImageError` or `Short`.
pub fn check_resources(image: &[u8], layout: &Layout) -> Result<(), Error> {
    for part in partitions(image, layout)? {
        if !part.compressed {
            continue;
        }
        let start = i64::from(part.address);
        let end = start + i64::from(part.length);
        let stored = bytes::slice(image, end - 2, end);
        // Python compares with an integer of any width: more than two bytes (a length under 2) never matches.
        if stored.len() > 2
            || u32::from(crc16_partition(bytes::slice(image, start, end - 2))) != bytes::be_int(image, end - 2, end)
        {
            return Err(would_not(format!("partition {:04x} CRC-16 mismatch", part.id)));
        }
        inflate(bytes::slice(image, start, end))?;
    }
    if Descriptor::at(image, layout.policy.descriptor_at)?.second != 0 {
        return Ok(()); // arming the second slot changes the descriptor the trailer CRC covers
    }
    let at = fw_layout::TRAILER_CRC_AT as i64;
    if crc32_boot(bytes::slice(image, 0, at)) != bytes::be_int(image, at, at + 4) {
        return Err(would_not("trailer CRC mismatch"));
    }
    Ok(())
}
