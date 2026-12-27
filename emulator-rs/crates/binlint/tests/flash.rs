//! The `flash` rule on small hand-encoded images that call the listed routine addresses. No firmware.

#![allow(clippy::indexing_slicing, clippy::expect_used)]

use binlint::{Input, Status, Target, check};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};

const BASE: u32 = 0x1000;
const CAVE: u32 = 0x1100;
const COPY: u32 = 0x29_e9d7;
const ERASE: u32 = 0x24_83b8;
const RET: [u8; 2] = [0x85, 0x29];

/// `bg.j` (or `bg.jal`) at `at` to `to`.
fn jump(at: u32, to: u32, link: bool) -> [u8; 4] {
    let offset = to.wrapping_sub(at) << 1;
    (0xe400_0000 | (offset & 0x03ff_fffe) | u32::from(!link)).to_be_bytes()
}

/// `bt.movi r6,value` for a value below 16.
fn set_type(value: u8) -> [u8; 2] {
    [0x98, 0xc0 | value]
}

/// A patch that replaces the function at `BASE` by: `bt.movi r6,kind` if any, then a jump (or call and return) to `to`.
fn input(kind: Option<u8>, to: u32, call: bool) -> Input {
    let mut stock = vec![0; 0x200];
    stock[..4].copy_from_slice(&[0x98, 0x61, 0x85, 0x29]);
    let mut code = Vec::new();
    if let Some(k) = kind {
        code.extend(set_type(k));
    }
    if call {
        // `bt.mov r10,r9` keeps the link register over the call.
        code.extend([0x89, 0x49]);
        code.extend(jump(CAVE + code.len() as u32, to, true));
        code.extend([0x89, 0x2a]);
        code.extend(RET);
    } else {
        code.extend(jump(CAVE + code.len() as u32, to, false));
    }
    let mut patched = stock.clone();
    patched[..4].copy_from_slice(&jump(BASE, CAVE, false));
    let at = (CAVE - BASE) as usize;
    patched[at..at + code.len()].copy_from_slice(&code);
    let functions = BTreeMap::from([(BASE, 4), (COPY, 187), (ERASE, 632)]);
    let allowed = ["bt.movi", "bt.jr", "bt.mov", "bg.j", "bg.jal"];
    Input {
        stock,
        target: Target::Patched(patched),
        base: BASE,
        functions: functions.clone(),
        bounds: functions,
        names: BTreeMap::new(),
        allowed: allowed.iter().flat_map(|m| (2..=4).map(move |n| ((*m).to_owned(), n))).collect::<BTreeSet<_>>(),
        policy: json!({"cave": [CAVE, CAVE + 0x80], "max_stack": 164, "drive": {}}),
        irq: json!({"status": "established", "unsaved_gprs": [], "stack_bytes": 100}),
        desc: json!({"replace": [{"function": "0x1000"}]}),
        roots: Vec::new(),
    }
}

fn flash(input: &Input) -> Status {
    check(input).expect("the input can be checked").status("flash")
}

#[test]
fn the_copy_routine_with_a_constant_ram_or_read_type() {
    for kind in [0, 3] {
        assert_eq!(flash(&input(Some(kind), COPY, false)), Status::Pass, "type {kind}");
        assert_eq!(flash(&input(Some(kind), COPY, true)), Status::Pass, "type {kind}, called");
    }
}

#[test]
fn the_copy_routine_with_any_other_type() {
    for call in [false, true] {
        for kind in [1, 2, 5, 9, 15] {
            assert_eq!(flash(&input(Some(kind), COPY, call)), Status::Fail, "type {kind}, call {call}");
        }
        assert_eq!(flash(&input(None, COPY, call)), Status::Fail, "the caller's type, call {call}");
    }
}

#[test]
fn a_jump_into_the_copy_routine() {
    assert_eq!(flash(&input(Some(3), COPY + 3, false)), Status::Fail);
}

#[test]
fn the_erase_routine() {
    assert_eq!(flash(&input(Some(3), ERASE, false)), Status::Fail);
    assert_eq!(flash(&input(None, ERASE, true)), Status::Fail);
}
