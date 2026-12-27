//! Stores into protected and unreserved RAM, on small hand-encoded images. No firmware.

#![allow(clippy::indexing_slicing, clippy::expect_used)]

use binlint::{Input, Status, Target, check};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

const BASE: u32 = 0x1000;
/// The heap break word of the image; stock value `HEAP`.
const WORD: u32 = 0x1040;
const HEAP: u32 = 0x10_0000;
const PROTECTED: u32 = 0x2000;

/// Stock: a return at `BASE` and the break word. `reserve` raises the word; `writes` is one declared write.
fn input(reserve: Option<u32>, write: u32) -> Input {
    let mut stock = vec![0; 0x200];
    stock[..2].copy_from_slice(&[0x85, 0x29]);
    let at = (WORD - BASE) as usize;
    stock[at..at + 4].copy_from_slice(&HEAP.to_le_bytes());
    let mut patched = stock.clone();
    let mut desc = json!({"lint": {"writes": [{"addr": write, "len": 4, "why": "x"}]}});
    if let Some(top) = reserve {
        patched[at..at + 4].copy_from_slice(&top.to_le_bytes());
        desc["reserve_heap"] = Value::from(top);
    }
    Input {
        stock,
        target: Target::Patched(patched),
        base: BASE,
        functions: BTreeMap::from([(BASE, 2)]),
        bounds: BTreeMap::from([(BASE, 2)]),
        names: BTreeMap::new(),
        allowed: BTreeSet::from([("bt.jr".to_owned(), 2)]),
        policy: json!({"cave": [0x1100, 0x1180], "max_stack": 164, "ram": {
            "no_write": [{"addr": PROTECTED, "len": 0x1000, "what": "protected"}],
            "heap": {"word": WORD, "base": HEAP, "end": HEAP + 0x1000, "module_reserve": HEAP + 0x100},
        }}),
        irq: json!({"status": "established", "unsaved_gprs": [], "stack_bytes": 100}),
        desc,
        roots: Vec::new(),
    }
}

fn status(input: &Input, rule: &str) -> Status {
    check(input).expect("the input can be checked").status(rule)
}

#[test]
fn a_declared_write_to_ordinary_ram() {
    assert_eq!(status(&input(None, 0x5000), "writes"), Status::Pass);
}

#[test]
fn a_declared_write_into_the_protected_range() {
    assert_eq!(status(&input(None, PROTECTED + 0x20), "writes"), Status::Fail);
    assert_eq!(status(&input(None, PROTECTED - 2), "writes"), Status::Fail);
}

#[test]
fn heap_without_and_with_a_reservation() {
    assert_eq!(status(&input(None, HEAP + 0x10), "writes"), Status::Fail);
    let reserved = input(Some(HEAP + 0x100), HEAP + 0x10);
    assert_eq!(status(&reserved, "writes"), Status::Pass);
    assert_eq!(status(&reserved, "declared"), Status::Pass);
    assert_eq!(status(&input(Some(HEAP + 0x100), HEAP + 0xfe), "writes"), Status::Fail);
}

#[test]
fn a_reservation_the_image_does_not_make() {
    let mut i = input(None, 0x5000);
    i.desc["reserve_heap"] = Value::from(HEAP + 0x100);
    assert!(check(&i).is_err());
}
