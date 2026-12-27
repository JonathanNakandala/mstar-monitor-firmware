//! The loader's dormant second-image path (`fwtool/slots.py`). Offline: it builds images, it writes nothing.

use fw_layout::{Layout, SECTOR};
use mstar_checksums::crc32_boot;

use crate::{Descriptor, Error, app_stream, bytes, loader, module};

/// The slot's header sector.
pub const SLOT_DESCRIPTOR: i64 = fw_layout::FREE_AREA;
const SLOT_MAGIC: i64 = fw_layout::SLOT_MAGIC_AT;
/// Where the slot's copy of the application starts.
pub const SLOT_PREFIX: i64 = fw_layout::FREE_AREA + 0x1080;
const FIXED_WINDOW: u32 = 1;

/// The sectors a power cut must not catch being erased while the slot is armed.
#[must_use]
pub fn live_sectors() -> [i64; 2] {
    [SLOT_DESCRIPTOR, fw_layout::sector_of(SLOT_PREFIX + fw_layout::SECOND_MAGIC_POINTER_AT as i64)]
}

fn fail<T>(why: impl Into<String>) -> Result<T, Error> {
    Err(Error::Slot(why.into()))
}

/// The primary's copy, with the magic pointer of the slot.
fn slot_copy(patched: &[u8], desc: &Descriptor) -> Result<Vec<u8>, Error> {
    let mut copy = bytes::slice(patched, i64::from(desc.prefix), i64::from(desc.end)).to_vec();
    bytes::put_le32(&mut copy, fw_layout::SECOND_MAGIC_POINTER_AT, &[SLOT_MAGIC as u32])?;
    Ok(copy)
}

fn image_length(patched: &[u8], desc: &Descriptor) -> Result<i64, Error> {
    bytes::le32(patched, i64::from(desc.prefix) + fw_layout::IMAGE_LENGTH_AT as i64).map(i64::from)
}

/// `current` plus a second slot holding the application of `patched`.
///
/// # Errors
/// `Slot` or `Short`.
pub fn add_second_slot(current: &[u8], patched: &[u8], layout: &Layout) -> Result<Vec<u8>, Error> {
    for image in [current, patched] {
        if bytes::slice(image, fw_layout::MODULE_AREA, fw_layout::MODULE_AREA + 4) == module::MAGIC {
            return fail("a module is installed where the slot goes: disarm and erase it first");
        }
    }
    let desc = Descriptor::at(patched, layout.policy.descriptor_at)?;
    let end = SLOT_PREFIX + image_length(patched, &desc)?;
    if end > 0x40_0000 {
        return fail("the slot would pass 4 MB");
    }
    let copy = slot_copy(patched, &desc)?;
    let mut header = vec![0xFF; SECTOR as usize];
    let words = [SLOT_PREFIX as u32, desc.load, desc.load_end, end as u32, 0, crc32_boot(&copy), 0, 0];
    bytes::put_le32(&mut header, 0, &words)?;
    let magic_at = (SLOT_MAGIC - SLOT_DESCRIPTOR) as usize;
    bytes::put_le32(&mut header, magic_at, &[fw_layout::SECOND_MAGIC])?;
    let mut out = current.to_vec();
    bytes::assign(&mut out, SLOT_DESCRIPTOR, SLOT_DESCRIPTOR + SECTOR, &header);
    bytes::assign(&mut out, SLOT_PREFIX, end, &copy);
    Ok(out)
}

/// `current` with the slot's copy replaced, and the slot's header untouched.
///
/// # Errors
/// `Slot`, `Short` or `ImageError`.
pub fn update_second_slot(current: &[u8], patched: &[u8], layout: &Layout) -> Result<Vec<u8>, Error> {
    let desc2 = Descriptor::at(current, SLOT_DESCRIPTOR)?;
    if bytes::le32(current, SLOT_MAGIC)? != fw_layout::SECOND_MAGIC || i64::from(desc2.prefix) != SLOT_PREFIX {
        return fail("there is no slot to update: write one with add_second_slot");
    }
    let desc = Descriptor::at(patched, layout.policy.descriptor_at)?;
    let length = image_length(patched, &desc)?;
    if (SLOT_PREFIX + length, desc.load, desc.load_end) != (i64::from(desc2.end), desc2.load, desc2.load_end) {
        return fail("the new application needs another header (length or load address)");
    }
    let copy = slot_copy(patched, &desc)?;
    if crc32_boot(&copy) != desc2.crc {
        return fail(
            "the new application does not have the CRC-32 the slot's header holds: build it, and the one in the \
slot, with `fwtool build` from one base",
        );
    }
    let mut out = current.to_vec();
    bytes::assign(&mut out, SLOT_PREFIX, i64::from(desc2.end), &copy);
    for sector in live_sectors() {
        if bytes::slice(&out, sector, sector + SECTOR) != bytes::slice(current, sector, sector + SECTOR) {
            return fail(format!(
                "sector {sector:#x} would change: the loader follows it while the slot is armed, so turn the slot \
off first"
            ));
        }
    }
    let booted = loader::boot(&armed(&out, layout)?, layout)?;
    if booted.slot != "second" || booted.app != app_stream(patched, layout)?.data {
        return fail(format!("the loader would not run the new application from the slot: {}", booted.reason));
    }
    Ok(out)
}

fn armed(image: &[u8], layout: &Layout) -> Result<Vec<u8>, Error> {
    let at = layout.policy.descriptor_at;
    let sector = armed_descriptor_sector(image, layout)?;
    let mut out = image.to_vec();
    bytes::assign(&mut out, at, at + SECTOR, &sector);
    Ok(out)
}

/// The descriptor sector with the second slot armed. External programmer only.
///
/// # Errors
/// `Short`.
pub fn armed_descriptor_sector(image: &[u8], layout: &Layout) -> Result<Vec<u8>, Error> {
    let at = layout.policy.descriptor_at;
    let mut sector = bytes::slice(image, at, at + SECTOR).to_vec();
    bytes::put_le32(&mut sector, 0x18, &[SLOT_DESCRIPTOR as u32, FIXED_WINDOW])?;
    Ok(sector)
}

/// The image as it would be after arming, checked to boot the second slot.
///
/// # Errors
/// `Slot`, `WouldNotBoot` or `Short`.
pub fn arm(image: &[u8], layout: &Layout) -> Result<Vec<u8>, Error> {
    let out = armed(image, layout)?;
    let result = loader::boot(&out, layout)?;
    if result.slot != "second" {
        return fail(format!("the loader would not use the second slot: {}", result.reason));
    }
    Ok(out)
}

/// Why `image` may not be written: a module together with a second slot.
///
/// # Errors
/// `Short`.
pub fn slot_module_conflict(image: &[u8], layout: &Layout) -> Result<Option<&'static str>, Error> {
    let module_in = bytes::slice(image, fw_layout::MODULE_AREA, fw_layout::MODULE_AREA + 4) == module::MAGIC;
    let slot_in = bytes::slice(image, SLOT_MAGIC, SLOT_MAGIC + 4) == fw_layout::SECOND_MAGIC.to_le_bytes();
    let armed = i64::from(bytes::le32(image, layout.policy.descriptor_at + 0x18)?) == SLOT_DESCRIPTOR;
    Ok(if module_in && armed {
        Some("the target arms the second slot and holds a module: the loader would skip the slot")
    } else if module_in && slot_in {
        Some("the target holds both a second slot and a module: they share flash and exclude each other")
    } else {
        None
    })
}
