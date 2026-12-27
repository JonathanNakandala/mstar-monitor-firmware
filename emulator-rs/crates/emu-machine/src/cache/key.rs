//! The cache key: a SHA-256 over everything that decides what a boot computes. A change in any of them is a different
//! key, so the cache can only miss, never return a snapshot of another boot.
//!
//! * the flash image bytes as given (after any patch), hashed at run time;
//! * the board profile: its parsed content and JSON, and the text of its register tables (a table edit changes it);
//! * the emulator: `EMU_BUILD_FINGERPRINT` (`build.rs`: the source of the simulation crates and the embedded data),
//!   the snapshot version and the cache format;
//! * the boot parameters (`BootTarget`), and the flags of the machine the cache builds: no events schedule, no
//!   EEPROM, strict table (not learn mode).

use super::BootTarget;
use crate::board::Board;
use emu_core::EmuResult;
use sha2::{Digest, Sha256};
use std::fmt::Write;

fn field(h: &mut Sha256, name: &str, value: &[u8]) {
    h.update((name.len() as u64).to_le_bytes());
    h.update(name.as_bytes());
    h.update((value.len() as u64).to_le_bytes());
    h.update(value);
}

/// Lower-case hex of bytes.
pub(super) fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut out, b| {
        let _ = write!(out, "{b:02x}");
        out
    })
}

/// A short, stable text of the board profile's content (also what the reports print).
///
/// # Errors
/// `InvalidImage` if a register table of the profile cannot be found.
pub(super) fn board_digest(board: &Board) -> EmuResult<[u8; 32]> {
    let mut h = Sha256::new();
    field(&mut h, "board.debug", format!("{board:?}").as_bytes());
    field(&mut h, "board.tables", &board.table_bytes()?);
    Ok(h.finalize().into())
}

/// The key of a boot of `image` on `board` to `target`.
///
/// # Errors
/// As [`board_digest`].
pub(super) fn derive(image: &[u8], board: &Board, target: &BootTarget) -> EmuResult<[u8; 32]> {
    let mut h = Sha256::new();
    field(&mut h, "cache.format", &super::store::FORMAT.to_le_bytes());
    field(&mut h, "snapshot.version", &crate::snapshot::VERSION.to_le_bytes());
    field(&mut h, "emulator.build", env!("EMU_BUILD_FINGERPRINT").as_bytes());
    field(&mut h, "image.sha256", &Sha256::digest(image));
    field(&mut h, "board.id", board.id.as_bytes());
    field(&mut h, "board.digest", &board_digest(board)?);
    field(&mut h, "target", target.describe().as_bytes());
    field(&mut h, "machine", b"strict;no-eeprom;no-events");
    Ok(h.finalize().into())
}
