//! Compiled code can rely on a divide by zero taking vector 2 under `emu bare` [I: vendor simulator, silicon
//! unconfirmed]. `fixtures/bare/divzero.s` installs a handler at 0x200200, divides 100 by `r10` into r6 = 0x1234 and
//! writes r6 to the exit port.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{code, emu, stdout};
use serde_json::Value;
use std::path::PathBuf;

fn run(args: &[&str]) -> (Value, i32) {
    let p = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/bare/divzero.bin");
    let mut a = vec!["bare", "--json", p.to_str().unwrap()];
    a.extend_from_slice(args);
    let o = emu(&a);
    (serde_json::from_str(&stdout(&o)).unwrap_or_else(|e| panic!("{e}: {}", stdout(&o))), code(&o))
}

#[test]
fn a_zero_divisor_takes_the_handler_and_leaves_the_destination_alone() {
    let (v, status) = run(&[]);
    assert_eq!((v["end"]["reason"].as_str(), status), (Some("exit"), 4), "{v}");
    assert_eq!(v["exit_code"], 0x1234, "r6 kept its marker: the divide was skipped by the handler");
    assert_eq!(v["registers"]["r20"], 2, "the handler ran with vector 2");
}

#[test]
fn a_non_zero_divisor_divides_and_takes_no_exception() {
    let (v, _) = run(&["--arg", "r10=7"]);
    assert_eq!(v["exit_code"], 14);
    assert_eq!(v["registers"]["r20"], 0, "the handler did not run");
}
