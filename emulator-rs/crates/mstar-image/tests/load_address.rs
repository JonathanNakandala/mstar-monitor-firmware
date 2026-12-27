//! The descriptor finder and the per-image load address: 0x200000 stays the default and wins when present, 0x180000
//! (the MST9U3 projector image) is found when it is the only one, any other address is not a descriptor.
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use mstar_image::{ImageError, LOAD_ADDRESS, LOAD_ADDRESSES, find_descriptor, find_descriptor_at};

const PREFIX: usize = 0x2_0080;

fn with_pair(at: usize, load: u32) -> Vec<u8> {
    let mut d = vec![0u8; 0x3_0000];
    d[at..at + 4].copy_from_slice(&(PREFIX as u32).to_le_bytes());
    d[at + 4..at + 8].copy_from_slice(&load.to_le_bytes());
    d
}

#[test]
fn default_is_first_and_unchanged() {
    assert_eq!(LOAD_ADDRESSES[0], LOAD_ADDRESS);
    let d = with_pair(0x1_0000, LOAD_ADDRESS);
    assert_eq!(find_descriptor(&d, PREFIX), Ok(0x1_0000));
    assert_eq!(find_descriptor_at(&d, PREFIX, LOAD_ADDRESS), Ok(0x1_0000));
}

#[test]
fn projector_load_address_is_found() {
    let d = with_pair(0x1_0000, 0x18_0000);
    assert_eq!(find_descriptor(&d, PREFIX), Ok(0x1_0000));
    assert_eq!(find_descriptor_at(&d, PREFIX, LOAD_ADDRESS), Err(ImageError::DescriptorNotFound));
}

#[test]
fn default_address_wins_over_an_earlier_other_pair() {
    let mut d = with_pair(0x8000, 0x18_0000);
    let e = with_pair(0x1_0000, LOAD_ADDRESS);
    d[0x1_0000..0x1_0008].copy_from_slice(&e[0x1_0000..0x1_0008]);
    assert_eq!(find_descriptor(&d, PREFIX), Ok(0x1_0000));
}

#[test]
fn unknown_address_is_not_found() {
    let d = with_pair(0x1_0000, 0x10_0000);
    assert_eq!(find_descriptor(&d, PREFIX), Err(ImageError::DescriptorNotFound));
}
