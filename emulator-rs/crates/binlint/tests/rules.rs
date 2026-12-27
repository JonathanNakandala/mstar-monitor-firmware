//! Every rule on small hand-encoded images: one clean patch, then one planted fault of each kind. No firmware.

#![allow(clippy::indexing_slicing, clippy::expect_used)]

mod stack;

use binlint::{Input, Report, Status, Target, check, input_json};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

const BASE: u32 = 0x1000;
const CAVE: u32 = 0x1100;
/// `bt.movi r3,1; bt.jr r9`, and a bare `bt.jr r9`.
const GET: [u8; 4] = [0x98, 0x61, 0x85, 0x29];
const RET: [u8; 2] = [0x85, 0x29];

/// `bg.j` (or `bg.jal`) at `at` to `to`.
fn jump(at: u32, to: u32, link: bool) -> [u8; 4] {
    let offset = to.wrapping_sub(at) << 1;
    (0xe400_0000 | (offset & 0x03ff_fffe) | u32::from(!link)).to_be_bytes()
}

fn put(image: &mut [u8], at: u32, bytes: &[u8]) {
    let from = (at - BASE) as usize;
    image[from..from + bytes.len()].copy_from_slice(bytes);
}

/// Stock: a function of 4 bytes at `BASE` and one of 2 at `BASE + 0x10`.
fn stock() -> Vec<u8> {
    let mut image = vec![0; 0x200];
    put(&mut image, BASE, &GET);
    put(&mut image, BASE + 0x10, &RET);
    image
}

/// A patch that replaces the first function by `code` in the free space.
fn input(code: &[u8]) -> Input {
    let mut patched = stock();
    put(&mut patched, BASE, &jump(BASE, CAVE, false));
    put(&mut patched, CAVE, code);
    let allowed = ["bt.movi", "bt.jr", "bt.mov", "bg.j", "bg.jal", "bn.addi", "bn.sw", "bg.movhi", "bn.lwz"];
    Input {
        stock: stock(),
        target: Target::Patched(patched),
        base: BASE,
        functions: BTreeMap::from([(BASE, 4), (BASE + 0x10, 2), (BASE + 0x20, 4)]),
        bounds: BTreeMap::from([(BASE, 4), (BASE + 0x10, 2), (BASE + 0x20, 4)]),
        names: BTreeMap::from([("get".to_owned(), BASE)]),
        allowed: allowed.iter().flat_map(|m| (2..=4).map(move |n| ((*m).to_owned(), n))).collect(),
        policy: json!({"cave": [CAVE, CAVE + 0x80], "max_stack": 164, "drive": {}}),
        irq: json!({"status": "established", "unsaved_gprs": [], "stack_bytes": 100}),
        desc: json!({"replace": [{"function": "get"}]}),
        roots: Vec::new(),
    }
}

fn run(input: &Input) -> Report {
    check(input).expect("the input can be checked")
}

fn fails(input: &Input, rule: &str) {
    let report = run(input);
    assert_eq!(report.status(rule), Status::Fail, "{rule}: {}", report.json());
}

#[test]
fn a_clean_patch_passes() {
    let report = run(&input(&GET));
    assert_eq!(report.verdict(), Status::Pass, "{}", report.json());
}

#[test]
fn a_change_nobody_declared() {
    let mut i = input(&GET);
    if let Target::Patched(p) = &mut i.target {
        p[0x10] = 0;
    }
    fails(&i, "declared");
}

#[test]
fn a_stock_branch_into_the_replaced_bytes() {
    let mut i = input(&GET);
    let branch = jump(BASE + 0x20, BASE + 2, false);
    put(&mut i.stock, BASE + 0x20, &branch);
    if let Target::Patched(p) = &mut i.target {
        put(p, BASE + 0x20, &branch);
    }
    fails(&i, "inbound");
}

#[test]
fn a_call_to_the_middle_of_nowhere() {
    fails(&input(&jump(CAVE, BASE + 0x12, true)), "branches");
}

#[test]
fn a_numeric_target_that_the_bytes_do_not_reach() {
    let mut i = input(&GET);
    let mut patched = stock();
    put(&mut patched, BASE, &jump(BASE, BASE + 0x10, false));
    i.target = Target::Patched(patched);
    i.desc = json!({"instructions": [{"at": BASE, "expect": "a\nb", "asm": "bg.j 0x1020"}]});
    fails(&i, "intent");
}

#[test]
fn an_instruction_off_the_list() {
    let mut i = input(&GET);
    i.allowed.retain(|(m, _)| m != "bt.movi");
    fails(&i, "allowed");
}

#[test]
fn running_into_unused_space() {
    fails(&input(&GET[..2]), "decode");
}

/// `bg.movhi r7,0x3f; bn.sw 0(r7),r3; bt.jr r9`.
const WRITE: [u8; 9] = [0xc0, 0xe0, 0x07, 0xe1, 0x0c, 0x67, 0x00, 0x85, 0x29];

#[test]
fn a_write_to_an_undeclared_address() {
    let mut i = input(&WRITE);
    fails(&i, "writes");
    i.desc["lint"] = json!({"writes": [{"addr": "0x3f0000", "len": 4}]});
    assert_eq!(run(&i).status("writes"), Status::Pass);
}

#[test]
fn recursion_and_a_variable_frame() {
    fails(&input(&jump(CAVE, CAVE, true)), "stack");
    // bt.mov r1,r3
    fails(&input(&[0x88, 0x23, 0x85, 0x29]), "stack");
}

#[test]
fn a_callee_saved_register_and_the_stack_pointer_stay() {
    // bt.movi r10,1
    fails(&input(&[0x99, 0x41, 0x85, 0x29]), "abi");
    // bn.addi r1,r1,-16
    fails(&input(&[0x1c, 0x21, 0xf0, 0x85, 0x29]), "abi");
}

#[test]
fn the_register_list_of_the_interrupt_work() {
    let mut i = input(&GET);
    i.irq = Value::Null;
    let report = run(&i);
    assert_eq!(report.status("irq-registers"), Status::NotChecked);
    assert_eq!(report.verdict(), Status::NotChecked);
    i.irq = json!({"status": "not-established", "unsaved_gprs": [3]});
    fails(&i, "irq-registers");
}

#[test]
fn a_module_is_checked_from_its_header() {
    let body = [&[0x99, 0x41][..], &RET].concat();
    let mut file = b"AEMD".to_vec();
    for word in [0, 0, 0x2000, body.len() as u32, 0, 0, 0] {
        file.extend(u32::to_le_bytes(word));
    }
    file.extend(&body);
    let mut i = input(&GET);
    i.target = Target::Module(file);
    i.desc = Value::Null;
    i.allowed = BTreeSet::from([("bt.movi".to_owned(), 2), ("bt.jr".to_owned(), 2)]);
    fails(&i, "abi");
}

#[test]
fn a_private_convention_inside_a_module_is_followed_to_its_entry() {
    // entry saves r9, calls a helper that writes r10, restores r9 and returns.
    let at = 0x2000;
    let save = [0x1c, 0x21, 0xfc, 0x0d, 0x21, 0x00];
    let back = [0x0d, 0x21, 0x02, 0x1c, 0x21, 0x04, 0x85, 0x29];
    let helper = at + 18;
    let body = [&save[..], &jump(at + 6, helper, true), &back, &[0x99, 0x41], &RET].concat();
    let mut file = b"AEMD".to_vec();
    for word in [0, 0, at, body.len() as u32, 0, 0, 0] {
        file.extend(u32::to_le_bytes(word));
    }
    file.extend(&body);
    let mut i = input(&GET);
    i.target = Target::Module(file);
    i.desc = Value::Null;
    i.allowed.extend([
        ("bn.addi".to_owned(), 3),
        ("bn.sw".to_owned(), 3),
        ("bn.lwz".to_owned(), 3),
        ("bg.jal".to_owned(), 4),
    ]);
    let report = run(&i);
    let text = report.json().to_string();
    assert!(text.contains("r10 changed"), "{text}");
    assert_eq!(text.matches("changed").count(), 1, "only the entry is judged: {text}");
}

/// `code` (one instruction) and a return, checked with every mnemonic allowed, so only the other rules can object.
fn planted(mnemonic: &str, code: &[u8]) -> Input {
    let mut i = input(&[code, &RET[..]].concat());
    i.allowed.insert((mnemonic.to_owned(), code.len()));
    i
}

/// `bg.mfspr r5,r0,0x11` and `bg.mtspr r0,r5,0x11`; `bg.mtspr r3,r5,0x11`, where r3 is an unknown argument.
const MFSPR_SR: [u8; 4] = [0xc0, 0xa0, 0x01, 0x1f];
const MTSPR_SR: [u8; 4] = [0xc0, 0xa0, 0x01, 0x1d];
const MTSPR_COMPUTED: [u8; 4] = [0xc0, 0xa3, 0x01, 0x1d];

#[test]
fn state_that_interrupts_do_not_save() {
    let list = json!(["mv.", "bg.loop", "bg.am", "bg.pamac"]);
    for (mnemonic, code, by_name) in [
        ("mv.xor", [0xb0, 0x22, 0x18, 0x0e], false),  // vector registers
        ("bg.amac", [0xbc, 0x03, 0x20, 0x58], false), // an accumulator
        ("bg.lwq", [0xbc, 0x00, 0x00, 0x13], false),  // a queue
        ("bg.loop", [0xac, 0x60, 0x00, 0x09], true),  // loop registers: no operand shows them
        ("bg.pamac", [0xbc, 0x00, 0x00, 0x02], true),
    ] {
        let mut i = planted(mnemonic, &code);
        let report = run(&i);
        assert_eq!(report.status("allowed"), Status::Pass, "{}", report.json());
        assert_eq!(report.status("irq-registers") == Status::Fail, !by_name, "{mnemonic}: {}", report.json());
        i.irq["unsaved_mnemonic_prefixes"] = list.clone();
        let report = run(&i);
        assert_eq!(report.status("irq-registers"), Status::Fail, "{mnemonic}: {}", report.json());
        assert!(report.json()["rules"]["irq-registers"]["findings"].to_string().contains(mnemonic));
    }
}

#[test]
fn a_special_register_nobody_reviewed_fails_even_when_the_patch_declares_it() {
    for (mnemonic, code, key) in
        [("bg.mfspr", MFSPR_SR, "reviewed_spr_read"), ("bg.mtspr", MTSPR_SR, "reviewed_spr_write")]
    {
        let mut i = planted(mnemonic, &code);
        i.desc["lint"] = json!({"spr_read": [0x11], "spr_write": [0x11]});
        fails(&i, "irq-registers");
        assert_eq!(run(&i).status("spr"), Status::Pass);
        i.irq[key] = json!(["0x11"]);
        assert_eq!(run(&i).verdict(), Status::Pass, "{}", run(&i).json());
        i.irq["unsaved_sprs"] = json!(["0x11"]);
        fails(&i, "irq-registers");
    }
}

#[test]
fn a_computed_special_register_number_is_not_reviewed() {
    let mut i = planted("bg.mtspr", &MTSPR_COMPUTED);
    i.irq["reviewed_spr_write"] = json!(["0x11"]);
    fails(&i, "irq-registers");
    fails(&i, "spr");
}
