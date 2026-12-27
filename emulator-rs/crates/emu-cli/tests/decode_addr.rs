//! `emu decode` address column: `--pc` is the address of the first decoded byte, `--offset` only skips file bytes.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, scratch, stdout};

/// A file whose bytes at 0x10 are `bt.jr r9` (85 29) followed by a `bn.nop`.
fn file(name: &str) -> String {
    let dir = scratch(name);
    let path = dir.join("code.bin");
    let mut bytes = vec![0u8; 0x10];
    bytes.extend_from_slice(&[0x85, 0x29, 0x00, 0x00, 0x00]);
    std::fs::write(&path, bytes).unwrap();
    path.to_str().unwrap().to_owned()
}

fn first_address(args: &[&str]) -> String {
    let o = emu(args);
    assert_eq!(code(&o), 0);
    let text = stdout(&o);
    text.lines().next().unwrap().split_whitespace().next().unwrap().to_owned()
}

#[test]
fn pc_equal_to_offset_is_not_doubled() {
    let f = file("decode_addr_a");
    assert_eq!(first_address(&["decode", &f, "--offset", "0x10", "--pc", "0x10", "--count", "1"]), "0x00000010");
}

#[test]
fn pc_is_the_address_of_the_first_decoded_byte() {
    let f = file("decode_addr_b");
    assert_eq!(first_address(&["decode", &f, "--offset", "0x10", "--pc", "0x4000", "--count", "1"]), "0x00004000");
}

#[test]
fn without_pc_a_file_shows_file_positions() {
    let f = file("decode_addr_c");
    assert_eq!(first_address(&["decode", &f, "--offset", "0x10", "--count", "1"]), "0x00000010");
    assert_eq!(first_address(&["decode", &f, "--count", "1"]), "0x00000000");
}

#[test]
fn hex_input_without_pc_starts_at_zero() {
    assert_eq!(first_address(&["decode", "85 29", "--count", "1"]), "0x00000000");
}
