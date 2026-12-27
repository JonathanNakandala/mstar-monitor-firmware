//! The released-partition search on made-up bytes: excluded runs, checksums and extensions.

#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use edid_modes::screened::{allowed, find, partitions};

fn summed(mut b: [u8; 128]) -> [u8; 128] {
    b[127] = 0u8.wrapping_sub(b[..127].iter().fold(0u8, |a, c| a.wrapping_add(*c)));
    b
}

fn base(extensions: u8) -> [u8; 128] {
    let mut b = [0u8; 128];
    b[..8].copy_from_slice(&edid_modes::base::MAGIC);
    b[20] = 0x80;
    b[126] = extensions;
    summed(b)
}

fn put(data: &mut [u8], at: usize, block: [u8; 128]) {
    data[at..at + 128].copy_from_slice(&block);
}

#[test]
fn excluded_runs_are_cut_out() {
    assert_eq!(allowed(100, &[(60, 10), (10, 20), (90, 50)]), [0..10, 30..60, 70..90]);
}

#[test]
fn only_whole_valid_blocks_outside_the_runs_are_taken() {
    let mut data = vec![0u8; 0x1000];
    put(&mut data, 0, base(1));
    let mut cta = [0u8; 128];
    cta[0] = 0x02;
    put(&mut data, 128, summed(cta));
    put(&mut data, 0x200, base(0)); // inside a run
    put(&mut data, 0x380, base(0)); // reaches into a run
    let mut bad = base(0);
    bad[30] ^= 1;
    put(&mut data, 0x600, bad);
    put(&mut data, 0x800, base(2)); // its extensions are not EDID blocks
    let found = find(&data, &[(0x200, 0x100), (0x3C0, 0x100)]);
    let got: Vec<(usize, usize, usize)> = found.iter().map(|e| (e.offset, e.length, e.expected_length)).collect();
    assert_eq!(got, [(0, 256, 256), (0x800, 128, 384)]);
}

#[test]
fn an_image_that_is_not_listed_gives_nothing() {
    assert!(partitions(&[0; 16], "other.bin").unwrap().is_empty());
}
