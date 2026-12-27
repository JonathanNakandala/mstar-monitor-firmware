//! `lint.body_call` on small hand-encoded loader modules: the one accepted form, and every way it is refused. No
//! firmware.

#![allow(clippy::indexing_slicing, clippy::expect_used)]

use binlint::{Input, Report, Status, Target, check};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

const LOAD: u32 = 0x53_2520;
const BODY: u32 = 0x53_4000;
/// `bn.addi r1,r1,-4; bn.sw 0(r1),r9` and `bn.lwz r9,0(r1); bn.addi r1,r1,4; bt.jr r9`.
const ENTER: [u8; 6] = [0x1c, 0x21, 0xfc, 0x0d, 0x21, 0x00];
const LEAVE: [u8; 8] = [0x0d, 0x21, 0x02, 0x1c, 0x21, 0x04, 0x85, 0x29];
/// `bg.movhi r6,0x53; bg.ori r6,r6,0x4000`: the address of the body.
const BASE: [u8; 8] = [0xc0, 0xc0, 0x0a, 0x61, 0xc8, 0xc6, 0x40, 0x00];
/// `bg.lwz r7,-12(r6)`: the entry offset of the header in front of the body.
const OFFSET: [u8; 4] = [0xec, 0xe6, 0xff, 0xf6];
/// `bn.add r7,r7,r6`.
const ADD: [u8; 3] = [0x40, 0xe7, 0x34];
/// `bt.jalr r7`.
const CALL: [u8; 2] = [0x84, 0xe8];
/// Where `CALL` is in `manager()`.
const SITE: u32 = LOAD + 21;

fn code(parts: &[&[u8]]) -> Vec<u8> {
    parts.concat()
}

/// What the manager does: the body's address, plus the entry offset it read, called.
fn manager() -> Vec<u8> {
    code(&[&ENTER, &BASE, &OFFSET, &ADD, &CALL, &LEAVE])
}

fn declaration(at: u32) -> Value {
    json!({"at": at, "body": BODY, "why": "the write route lints that body"})
}

/// A module of `body` with `lint` as its declarations.
fn input(body: &[u8], mut lint: Value) -> Input {
    lint["writes"] = json!([{"addr": BODY, "len": 0x1000, "why": "the loaded body"}]);
    let mut file = b"AEMD".to_vec();
    file.resize(32, 0);
    file[12..16].copy_from_slice(&LOAD.to_le_bytes());
    file[16..20].copy_from_slice(&(body.len() as u32).to_le_bytes());
    file.extend(body);
    let allowed = ["bn.addi", "bn.sw", "bn.lwz", "bt.jr", "bt.jalr", "bg.movhi", "bg.ori", "bg.lwz", "bn.add"];
    Input {
        stock: vec![0; 0x100],
        target: Target::Module(file),
        base: 0x1000,
        functions: BTreeMap::new(),
        bounds: BTreeMap::new(),
        names: BTreeMap::new(),
        allowed: allowed.iter().flat_map(|m| (2..=4).map(move |n| ((*m).to_owned(), n))).collect::<BTreeSet<_>>(),
        policy: json!({"cave": [0x1080, 0x10c0], "max_stack": 164, "drive": {}}),
        irq: json!({"status": "established", "unsaved_gprs": [], "stack_bytes": 100}),
        desc: json!({"lint": lint}),
        roots: Vec::new(),
    }
}

fn run(body: &[u8], lint: Value) -> Report {
    check(&input(body, lint)).expect("the input can be checked")
}

#[test]
fn the_declared_call_is_accepted_and_listed() {
    let report = run(&manager(), json!({"body_call": declaration(SITE)}));
    assert_eq!(report.verdict(), Status::Pass, "{}", report.json());
    let accepted = report.accepted();
    assert_eq!(accepted.len(), 1, "{accepted:?}");
    assert!(accepted[0].starts_with("0x532535: declared call of the body at 0x534000"), "{accepted:?}");
    assert!(accepted[0].contains("the write route lints that body"));
    assert_eq!(report.json()["accepted"].as_array().map(Vec::len), Some(1));
}

#[test]
fn without_a_declaration_nothing_changes() {
    let bare = run(&manager(), json!({}));
    assert_eq!(bare.status("branches"), Status::Fail);
    assert!(bare.accepted().is_empty());
    let indirect = run(&manager(), json!({"indirect": true}));
    assert_eq!(indirect.status("flash"), Status::NotChecked);
    assert_eq!(indirect.verdict(), Status::NotChecked);
    assert!(indirect.accepted().is_empty());
}

#[test]
fn a_call_that_moved_away_from_its_declaration() {
    for at in [SITE - 3, SITE + 2, LOAD] {
        let report = run(&manager(), json!({"body_call": declaration(at)}));
        assert_eq!(report.status("branches"), Status::Fail, "{at:#x}");
        assert_eq!(report.status("declared"), Status::Fail, "{at:#x}");
        assert!(report.accepted().is_empty());
    }
}

#[test]
fn a_second_call_through_a_register() {
    let twice = code(&[&ENTER, &BASE, &OFFSET, &ADD, &CALL, &BASE, &OFFSET, &ADD, &CALL, &LEAVE]);
    let report = run(&twice, json!({"body_call": declaration(SITE)}));
    assert_eq!(report.status("branches"), Status::Fail, "{}", report.json());
    assert_eq!(report.verdict(), Status::Fail);
}

#[test]
fn a_call_that_does_not_go_to_the_body() {
    // The value read, doubled (`bn.add r7,r7,r7`): the body's address is not in it.
    let unknown = code(&[&ENTER, &BASE, &OFFSET, &[0x40, 0xe7, 0x3c], &CALL, &LEAVE]);
    // Another address: `bg.movhi r6,0x54`.
    let elsewhere = code(&[&ENTER, &[0xc0, 0xc0, 0x0a, 0x81, 0xc8, 0xc6, 0x40, 0x00], &OFFSET, &ADD, &CALL, &LEAVE]);
    for body in [unknown, elsewhere] {
        let report = run(&body, json!({"body_call": declaration(SITE)}));
        assert_eq!(report.status("branches"), Status::Fail, "{}", report.json());
        assert_eq!(report.status("declared"), Status::Fail);
        assert!(report.accepted().is_empty());
    }
}

#[test]
fn a_declaration_with_no_call() {
    let report = run(&code(&[&ENTER, &BASE, &OFFSET, &ADD, &LEAVE]), json!({"body_call": declaration(SITE)}));
    assert_eq!(report.status("declared"), Status::Fail, "{}", report.json());
    assert_eq!(report.status("branches"), Status::Pass);
}

#[test]
fn declarations_that_cannot_be_used() {
    let whole = declaration(SITE);
    let without = |key: &str| {
        let mut d = whole.clone();
        d.as_object_mut().expect("an object").remove(key);
        d
    };
    let mut blank = whole.clone();
    blank["why"] = json!("  ");
    let mut elsewhere = whole.clone();
    elsewhere["body"] = json!(BODY + 0x10);
    for (what, lint) in [
        ("no at", json!({"body_call": without("at")})),
        ("no body", json!({"body_call": without("body")})),
        ("no why", json!({"body_call": without("why")})),
        ("blank why", json!({"body_call": blank})),
        ("with indirect", json!({"body_call": whole, "indirect": true})),
        ("a body the module does not write", json!({"body_call": elsewhere})),
    ] {
        assert!(check(&input(&manager(), lint)).is_err(), "{what}");
    }
}

#[test]
fn only_a_loader_module_may_declare_it() {
    let mut i = input(&manager(), json!({"body_call": declaration(SITE)}));
    i.target = Target::Patched(vec![0; 0x100]);
    assert!(check(&i).is_err());
    let mut slot = b"AESL".to_vec();
    slot.resize(32, 0);
    slot[12..16].copy_from_slice(&BODY.to_le_bytes());
    slot[16..20].copy_from_slice(&2u32.to_le_bytes());
    slot.extend([0x85, 0x29]);
    i.target = Target::Slot(slot);
    i.desc["hooks"] = json!([]);
    assert!(check(&i).is_err());
}
