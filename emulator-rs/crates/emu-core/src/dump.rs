//! The Dell UP2718Q flash dump as tests and models read it: the closed PM code range of both banks and Secure R2 are
//! skipped on disk (never read into memory).

use crate::{EmuError, EmuResult};
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

/// PM code addresses that are never read, in each bank.
pub const PM_CLOSED: std::ops::Range<usize> = 0x2520..0x2650;
/// The part of [`PM_CLOSED`] the 8051 must never execute. The last seven bytes are the head of bank-switch stub 0,
/// rebuilt from stub 1 (the stubs are identical up to the trampoline address).
pub const PM_FENCE: std::ops::Range<u16> = 0x2520..0x2649;
/// Flash offsets of the two PM banks.
pub const PM_BANKS: [usize; 2] = [0x1_0080, 0x2_0080];
/// Secure R2 in the flash.
const SECURE_R2: (usize, usize) = (0x15_E478, 0x17_E480);
/// Size of the flash chip.
const SIZE: usize = 0x100_0000;

/// Flash ranges that are never read from a dump.
pub const HOLES: [(usize, usize); 3] = [
    (PM_BANKS[0] + PM_CLOSED.start, PM_BANKS[0] + PM_CLOSED.end),
    (PM_BANKS[1] + PM_CLOSED.start, PM_BANKS[1] + PM_CLOSED.end),
    SECURE_R2,
];

/// Reads a 16 MiB dump, skipping [`HOLES`] on disk; they read 0xFF, except the head of bank-switch stub 0 in each
/// PM bank, which is rebuilt from stub 1.
///
/// # Errors
/// `InvalidImage` if the file cannot be read or is shorter than 16 MiB.
pub fn read_holed(path: &Path) -> EmuResult<Vec<u8>> {
    let fail = |e: std::io::Error| EmuError::InvalidImage(format!("{}: {e}", path.display()));
    let mut file = std::fs::File::open(path).map_err(fail)?;
    let mut image = vec![0xFF_u8; SIZE];
    let mut at = 0;
    for (from, to) in HOLES.into_iter().chain([(SIZE, SIZE)]) {
        file.seek(SeekFrom::Start(at as u64)).map_err(fail)?;
        let part = image.get_mut(at..from).ok_or_else(|| EmuError::InvalidImage("holes out of order".into()))?;
        file.read_exact(part).map_err(fail)?;
        at = to;
    }
    for base in PM_BANKS {
        image.copy_within(base + 0x265B..base + 0x2662, base + 0x2649);
    }
    Ok(image)
}

/// True for the Dell UP2718Q 16 MiB flash dump or its copy in the firmware library, told by file name and size (a
/// renamed copy is not recognised).
#[must_use]
pub fn is_dell_dump(path: &Path) -> bool {
    let real = std::fs::canonicalize(path).unwrap_or_else(|_| path.to_path_buf());
    let name = real.file_name().map(|n| n.to_string_lossy().to_ascii_lowercase()).unwrap_or_default();
    let named = name.starts_with("up2718q-full") || (name.contains("up2718q") && name.contains("full-dump"));
    named && std::fs::metadata(&real).is_ok_and(|m| usize::try_from(m.len()) == Ok(SIZE))
}

/// `std::fs::read` for any file that may be a firmware image: the Dell dump comes back through [`read_holed`], every
/// other file unchanged.
///
/// # Errors
/// As `std::fs::read`.
pub fn read(path: impl AsRef<Path>) -> std::io::Result<Vec<u8>> {
    let path = path.as_ref();
    if is_dell_dump(path) { read_holed(path).map_err(std::io::Error::other) } else { std::fs::read(path) }
}

/// Reads every byte, holes included. Only for a path that writes a flashable image: a holed image written to a chip
/// would erase Secure R2 and part of the PM code. `tests/dump_guard.rs` lists who may call it.
///
/// # Errors
/// As `std::fs::read`.
pub fn read_whole(path: impl AsRef<Path>) -> std::io::Result<Vec<u8>> {
    std::fs::read(path)
}
