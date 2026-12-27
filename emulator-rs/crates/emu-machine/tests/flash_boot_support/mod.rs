//! The stock dump as a scratch flash chip, and where its boot parts are.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::ScratchFlash;
use emu_testkit::repo_file;

pub const PREFIX_AT: u32 = 0x3_0080;
pub const DESCRIPTOR: u32 = 0x1_0000;
pub const CRC_WORD: u32 = DESCRIPTOR + 0x14;
/// The sector the loader patch changes, and the module sector the stub reads.
pub const LOADER_SECTOR: u32 = 0x3_0000;
pub const MODULE_AT: u32 = 0x37_4000;
/// A stage 2 block that runs only once its CRC compare has succeeded (found by tracing a good and a damaged image).
pub const CRC_PASSED: u32 = 0x0100_28E8;

pub fn stock() -> Option<ScratchFlash> {
    let image = emu_core::dump::read_holed(&repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()?;
    Some(ScratchFlash::new(&image).unwrap())
}
