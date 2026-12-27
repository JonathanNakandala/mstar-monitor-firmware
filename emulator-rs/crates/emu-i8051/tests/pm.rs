//! The run of the small 8051 start program of the Dell UP2718Q, and errors for a wrong button and a short image.
//! The first needs a flash dump and skips without it.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_i8051::stub;
use emu_testkit::{repo_file, skip_unless};

fn flash() -> Option<Vec<u8>> {
    emu_core::dump::read_holed(&repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()
}

#[test]
fn stub_run_has_the_recorded_counts() {
    let flash = skip_unless!(flash());
    let got = stub::run(&flash, 1000).unwrap();
    assert_eq!(got.steps, 72);
    assert_eq!(u64::from(got.parked_at), 135);
    assert_eq!(got.xdata_writes.len() as u64, 25);
    assert_eq!(got.direct_writes.len() as u64, 4);
    let mut total = 0u32;
    let all = got
        .xdata_writes
        .iter()
        .map(|(a, v)| (u32::from(*a), u32::from(*v)))
        .chain(got.direct_writes.iter().map(|(a, v)| (u32::from(*a), u32::from(*v))));
    for (n, (a, v)) in all.enumerate() {
        total = total.wrapping_add((a * 257 + v).wrapping_mul(n as u32 + 1));
    }
    assert_eq!(u64::from(total), 144_373_719);
}

#[test]
fn a_wrong_button_and_a_short_image_are_errors() {
    assert!(emu_i8051::pm::Pm::new(&[0u8; 100]).is_err());
    let mut pm = emu_i8051::pm::Pm::new(&vec![0u8; 0x30000]).unwrap();
    assert!(pm.press("volume").is_err());
}
