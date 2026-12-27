//! CRC-32 as the loader's DMA engine computes it: polynomial 0x04C11DB7, seed 0, MSB first (not reflected), no final
//! xor [C: `fwtool/checksums.py::crc32_boot`, equal to zlib's CRC-32 on bit-reversed bytes with the result reversed].
//! The implementation lives in the shared `mstar-checksums` crate (also used by the Python bridge); this module keeps
//! the public path the device models use.

pub use mstar_checksums::{crc32_boot, crc32_boot_update};

/// The polynomial the BDMA CRC mode supports (any other is refused by the engine model).
pub const POLY: u32 = mstar_checksums::CRC32_BOOT_POLY;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_is_zero_and_known_vectors() {
        assert_eq!(crc32_boot(&[]), 0);
        // CRC-32/MPEG-2 has init 0xFFFFFFFF; with init 0 the "123456789" check value is this one (computed by the
        // reference emulator, golden test `golden.rs` checks more).
        assert_eq!(crc32_boot(b"123456789"), 0x89A1_897F);
    }
}
