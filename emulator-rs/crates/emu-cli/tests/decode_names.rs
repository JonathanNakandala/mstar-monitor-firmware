//! `emu decode --names`: the default and `vendor` spellings agree (the decoder already prints vendor names), and an
//! unknown spelling is a usage error.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, stdout};

#[test]
fn vendor_names_equal_the_default_output() {
    // bt.jr r9, then a 24-bit word: the first lines must not change with --names vendor.
    let plain = emu(&["decode", "85 29 00 00 00", "--count", "2"]);
    let vendor = emu(&["decode", "85 29 00 00 00", "--count", "2", "--names", "vendor"]);
    assert_eq!(code(&plain), 0);
    assert_eq!(code(&vendor), 0);
    assert_eq!(stdout(&plain), stdout(&vendor));
}

#[test]
fn an_unknown_spelling_is_rejected() {
    assert_ne!(code(&emu(&["decode", "85 29", "--names", "fork"])), 0);
}
