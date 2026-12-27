//! The Dell UP2718Q flash dump as the two-processor model reads it: the closed PM code range of both banks and Secure R2
//! are skipped on disk (never read into memory) and left erased.

pub use emu_core::dump::{HOLES, PM_BANKS, PM_CLOSED, PM_FENCE, read_holed};
use emu_core::{EmuError, EmuResult};

/// The two 64 KiB code images of the 8051 from a flash image. The closed range is 0xFF except the rebuilt stub head.
///
/// # Errors
/// `InvalidImage` if the image is shorter than 0x30000 bytes.
pub fn code_images(image: &[u8]) -> EmuResult<Vec<Vec<u8>>> {
    let short = || EmuError::InvalidImage("flash shorter than 0x30000".into());
    PM_BANKS
        .iter()
        .map(|&base| {
            let mut out = vec![0xFF_u8; 0x1_0000];
            let length = 0x1_0000_usize.min(0x3_0000 - base);
            for (from, to) in [(0, PM_CLOSED.start), (PM_CLOSED.end, length)] {
                let source = image.get(base + from..base + to).ok_or_else(short)?;
                out.get_mut(from..to).ok_or_else(short)?.copy_from_slice(source);
            }
            out.copy_within(0x265B..0x2662, 0x2649);
            Ok(out)
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::{PM_BANKS, code_images};

    #[test]
    fn the_closed_range_is_not_copied_and_the_stub_head_is_rebuilt() {
        let mut image: Vec<u8> = (0..0x3_0000_u32).map(|i| (i % 251) as u8).collect();
        for base in PM_BANKS {
            image[base + 0x2520..base + 0x2650].fill(0x5A);
        }
        for (bank, out) in code_images(&image).unwrap().iter().enumerate() {
            assert!(out[0x2520..0x2649].iter().all(|b| *b == 0xFF), "bank {bank}");
            assert_eq!(out[0x2649..0x2650], out[0x265B..0x2662]);
            assert_eq!(out[0x2650], image[PM_BANKS[bank] + 0x2650]);
        }
    }
}
