//! Fixed addresses of the UP2718Q flash and what must never be written: the Rust port of the reference emulator's `layout`,
//! `chipcmds.py` and `holes.py`. The evidence for every rule is in those files, in `fwtool/`. Nothing here opens a device. The Python tool remains the only writer.
//!
//! Addresses are `i64` so that the answers for out-of-range and negative inputs match Python's.

#![forbid(unsafe_code)]

mod chip;
mod holes;
mod pages;
mod policy;
mod rules;

pub use chip::{COMMANDS, Command, Effect, KEPT_THOUGH_QUIET, UNLISTED_ERASE_ALIASES, hazards};
pub use holes::{BLANKED, HOLES, blank_ranges, image_refusal, sector_refusal};
pub use pages::{landing_page, module_landing, padding_page_of, sector_of};
pub use policy::{Policy, PolicyError, Range};
pub use rules::{Kind, Layout, WriteClass};

/// The chip's size: 16 MiB.
pub const FLASH_SIZE: i64 = 16 * 1024 * 1024;
/// MX25L12835F JEDEC id.
pub const JEDEC_ID: [u8; 3] = [0xC2, 0x20, 0x18];
/// Erase unit.
pub const SECTOR: i64 = 4096;
/// Program unit.
pub const PAGE: i64 = 256;
/// CRC-32 of `[0, TRAILER_CRC_AT)`, stored big-endian.
pub const TRAILER_CRC_AT: usize = 0x2C_2260;
/// Length of the uncompressed prefix.
pub const PREFIX_LENGTH: usize = 0x3800;
/// Offset of the image info magic inside the prefix.
pub const INFO_MAGIC_AT: usize = 0x1100;
/// The image info magic.
pub const INFO_MAGIC: u32 = 0x55AA_5678;
/// Offset of the marker inside the prefix.
pub const MARKER_AT: usize = 0x1147;
/// The marker.
pub const MARKER: [u8; 3] = [0xBE, 0xAD, 0xDE];
/// u32 LE image length inside the prefix.
pub const IMAGE_LENGTH_AT: usize = 0x114A;
/// u32 LE pointer to the second-slot magic inside the prefix.
pub const SECOND_MAGIC_POINTER_AT: usize = 0x114E;
/// The second-slot magic.
pub const SECOND_MAGIC: u32 = 0x55AA_ABCD;
/// From here up every program is one data byte per command.
pub const SAFE_FROM: i64 = 0x94_0000;
/// Zero-filled from here to the end of the chip.
pub const FREE_AREA: i64 = 0x2D_0000;
/// The stock flash driver cannot read at or above this.
pub const APP_READ_LIMIT: i64 = 0x80_0000;
/// Free flash that a target image may not change.
pub const NO_NEW_DATA: (i64, i64) = (0x40_0000, SAFE_FROM);
/// Partitions that are never written.
pub const PROTECTED_PARTITIONS: [u16; 2] = [0x0109, 0xD000];
/// The module sector.
pub const MODULE_AREA: i64 = 0x37_4000;
/// The loader's chosen area above the second slot (simulated chips only).
pub const SIM_MODULE_AREA: i64 = 0x44_0000;
/// Both module areas.
pub const MODULE_AREAS: [i64; 2] = [MODULE_AREA, SIM_MODULE_AREA];
/// [`module_landing`] of [`MODULE_AREA`].
pub const MODULE_LANDING: (i64, i64) = (0x02_3740, 0x02_3751);
/// Where an installed second slot has its magic.
pub const SLOT_MAGIC_AT: i64 = FREE_AREA + 0x40;
/// Erased padding in the PM bank.
pub const PADDING_START: i64 = 0x02_9400;
/// End of that padding.
pub const PADDING_END: i64 = 0x03_0000;
/// The fewest data bytes of a full-page program.
pub const FAST_MIN_BYTES: i64 = 2;
