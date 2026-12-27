//! The `drive` rule on small hand-encoded images. No firmware.

#![allow(clippy::indexing_slicing, clippy::expect_used)]

use binlint::{Input, Status, Target, check};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};

const BASE: u32 = 0x1000;
const CAVE: u32 = 0x1100;
/// A data byte with a tested range of values, and the one behind it without.
const RISE: u32 = 0x1040;
const BUDGET: u32 = 0x1041;
const RET: [u8; 2] = [0x85, 0x29];

/// Stock: a function of 2 bytes at `BASE`, two data bytes of 246. The patch changes the byte at `at` to `value`.
fn input(at: u32, value: u8) -> Input {
    let mut stock = vec![0; 0x200];
    stock[..2].copy_from_slice(&RET);
    stock[(RISE - BASE) as usize] = 246;
    stock[(BUDGET - BASE) as usize] = 246;
    let mut patched = stock.clone();
    patched[(at - BASE) as usize] = value;
    Input {
        stock,
        target: Target::Patched(patched),
        base: BASE,
        functions: BTreeMap::from([(BASE, 2)]),
        bounds: BTreeMap::from([(BASE, 2)]),
        names: BTreeMap::new(),
        allowed: BTreeSet::from([("bt.jr".to_owned(), 2), ("bg.jal".to_owned(), 4)]),
        policy: json!({"cave": [CAVE, CAVE + 0x80], "max_stack": 164, "drive": {
            "ranges": [{"addr": RISE, "len": 2, "what": "drive data"}],
            "bounds": [{"addr": RISE, "min": 192, "max": 246}],
            "calls": [{"addr": BASE, "what": "a setter"}],
        }}),
        irq: json!({"status": "established", "unsaved_gprs": [], "stack_bytes": 100}),
        desc: json!({"edits": [{"addr": at, "old": "f6", "new": "00"}]}),
        roots: Vec::new(),
    }
}

fn status(input: &Input) -> Status {
    check(input).expect("the input can be checked").status("drive")
}

#[test]
fn a_bounded_byte_within_its_range() {
    assert_eq!(status(&input(RISE, 192)), Status::Pass);
}

#[test]
fn a_bounded_byte_outside_its_range_even_when_declared() {
    assert_eq!(status(&input(RISE, 191)), Status::Fail);
    assert_eq!(status(&input(RISE, 247)), Status::Fail);
}

#[test]
fn a_drive_byte_without_a_range() {
    assert_eq!(status(&input(BUDGET, 245)), Status::Fail);
}

#[test]
fn a_declared_write_to_drive_data() {
    let mut i = input(RISE, 246);
    i.desc = json!({"lint": {"writes": [{"addr": BUDGET, "len": 1, "why": "x"}]}});
    assert_eq!(status(&i), Status::Fail);
}

#[test]
fn a_call_to_a_listed_setter() {
    // `bg.jal` from the free space to `BASE`, then `bt.jr r9`.
    let mut i = input(RISE, 246);
    let call = 0xe400_0000 | (BASE.wrapping_sub(CAVE) << 1) & 0x03ff_fffe;
    if let Target::Patched(p) = &mut i.target {
        let from = (CAVE - BASE) as usize;
        p[from..from + 4].copy_from_slice(&call.to_be_bytes());
        p[from + 4..from + 6].copy_from_slice(&RET);
    }
    i.desc = json!({});
    i.roots = vec![CAVE];
    assert_eq!(status(&i), Status::Fail);
}

#[test]
fn a_policy_without_the_list_is_not_a_pass() {
    let mut i = input(BUDGET, 0);
    i.policy = json!({"cave": [CAVE, CAVE + 0x80], "max_stack": 164});
    assert_eq!(status(&i), Status::NotChecked);
}
