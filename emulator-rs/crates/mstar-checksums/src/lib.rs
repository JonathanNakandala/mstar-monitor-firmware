//! The three checksums of an `MStar` firmware image, std only, no dependencies, no unsafe.
//!
//! | function | algorithm | check value of `"123456789"` |
//! |---|---|---|
//! | [`crc32_boot`] | CRC-32, poly `0x04C11DB7`, init 0, MSB first (not reflected), xorout 0 (the BDMA engine) | `0x89A1897F` |
//! | [`crc16_partition`] | CRC-16, poly `0x8005`, init 0, MSB first, xorout 0 (partition tail, stored big endian) | `0xFEE8` |
//! | [`sum16`] | sum of all bytes modulo 65536 (what the Dell updater compares) | `0x01DD` |
//!
//! Each has a one-shot function, a `*_update(state, data)` function that continues from a previous result (the
//! start state is 0 for all three), and a streaming struct with `update` and `finalize`. Tables are built at
//! compile time by `const fn`. Golden vectors shared with the Python tests: `vectors/checksums.tsv` in `mstar-py`.
#![forbid(unsafe_code)]

mod crc16;
mod crc32;
mod sum;

pub use crc16::{CRC16_PARTITION_POLY, Crc16Partition, crc16_partition, crc16_partition_update};
pub use crc32::{CRC32_BOOT_POLY, Crc32Boot, crc32_boot, crc32_boot_update};
pub use sum::{Sum16, sum16, sum16_update};
