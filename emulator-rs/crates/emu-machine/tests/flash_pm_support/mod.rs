//! The PM 8051 next to the whole-flash boot: both processors on one flash image and one register array.
//! Modelled coupling only: the XDATA bridge (0x3c00..), the GPIO, wake-block and semaphore registers, and the
//! application's 8051 reset sequence. The key range of the PM program and Secure R2 are never read from the dump.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

pub mod pm;
pub mod system;

use emu_machine::HOLES;
use emu_machine::ScratchFlash;
use emu_testkit::repo_file;

#[allow(unused_imports, reason = "not every test binary names them")]
pub use crate::flash_boot_support::*;

/// The dump with the closed ranges skipped on disk and left as 0xFF.
pub fn stock_holed() -> Option<ScratchFlash> {
    let image = emu_machine::read_holed(&repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()?;
    Some(ScratchFlash::new(&image).unwrap())
}

/// `image` with `length` bytes at `at` erased, skipping the closed ranges.
pub fn erased(image: &ScratchFlash, at: u32, length: u32) -> ScratchFlash {
    let mut out = image.clone();
    let mut from = at as usize;
    let end = (at + length) as usize;
    for (low, high) in HOLES.into_iter().chain([(end, end)]) {
        let stop = low.min(end);
        if stop > from {
            out.put(from as u32, &vec![0xFF; stop - from]).unwrap();
        }
        from = from.max(high);
    }
    out
}

/// The two 64 KiB code images of the 8051 (closed range 0xFF, stub 0 rebuilt).
pub fn code_images(image: &[u8]) -> Vec<Vec<u8>> {
    emu_machine::code_images(image).expect("a flash image")
}
