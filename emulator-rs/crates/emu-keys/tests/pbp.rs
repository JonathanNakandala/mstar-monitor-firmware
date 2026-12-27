//! OK on a PIP/PBP mode (PBP) in the Dell menu halted the machine on `unknown register 0xa0205c08` (the
//! window). The sidecar `registers/dell-up2718q.pbp.registers.json` lists it and the other registers of the PIP/PBP
//! apply and its panel entries. Default tier: the sidecar parses, is in the Dell table and overlaps no other sidecar.
//! Ignored tier (skips when the stock dump is absent): the PIP/PBP route walks strict with no halt.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::{Driver, Probe, parse};
use emu_machine::cache::{self, BootTarget};
use emu_machine::embedded;
use emu_testkit::repo_file;
use std::collections::BTreeSet;

const PBP: &str = include_str!("../../../data/boards/registers/dell-up2718q.pbp.registers.json");
const OTHERS: [&str; 2] = [
    include_str!("../../../data/boards/registers/dell-up2718q.input_select.registers.json"),
    include_str!("../../../data/boards/registers/dell-up2718q.menu_walk.registers.json"),
];

/// The `"0x..."` keys at the start of a row line.
fn addresses(text: &str) -> BTreeSet<u32> {
    text.lines()
        .filter_map(|l| l.trim_start().strip_prefix("\"0x"))
        .filter_map(|l| u32::from_str_radix(l.split('"').next()?, 16).ok())
        .collect()
}

#[test]
fn the_pbp_sidecar_parses_is_in_the_dell_table_and_overlaps_no_other_sidecar() {
    let mine = addresses(PBP);
    assert_eq!(mine.len(), 33, "{mine:x?}");
    for o in OTHERS {
        assert!(mine.is_disjoint(&addresses(o)), "overlaps another sidecar");
    }
    let table = embedded("dell-up2718q").unwrap().load_table().unwrap();
    for a in &mine {
        assert!(table.get(*a).is_some(), "{a:#x} is not in the Dell table");
    }
    assert!(PBP.lines().filter(|l| l.contains("\"0x")).all(|l| l.contains("\"grade\": \"I\"") && l.contains("note")));
}

fn probe() -> Probe {
    Probe { ui_state: Some(0x46_e088), page_var: Some(0x46_e134), focus_word: Some(0x3f_e22c), names: vec![] }
}

/// Opens PIP/PBP (menu 4), picks mode `mode` (1 PIP small, 2 PIP large, 3 PBP) in its list, lets the apply and its
/// message run, reopens the panel, presses OK on entry `entry` and on option `opt` of its list, then backs out.
fn script(mode: usize, entry: usize, opt: usize) -> String {
    let mut s = String::from("plug\nwait 10000\ntap ok 300 3000\ntap ok 300 3000\n");
    s.push_str(&"tap down 300 3000\n".repeat(4));
    s.push_str("tap ok 300 8000\ntap ok 300 3000\n");
    s.push_str(&"tap down 300 3000\n".repeat(mode));
    s.push_str("tap ok 300 20000\nwait 30000\ntap ok 300 3000\ntap ok 300 3000\ntap ok 300 8000\n");
    s.push_str(&"tap down 300 3000\n".repeat(entry));
    s.push_str("tap ok 300 3000\n");
    s.push_str(&"tap down 300 3000\n".repeat(opt));
    s.push_str("tap ok 300 20000\nwait 40000\n");
    s.push_str(&"tap back 300 3000\n".repeat(4));
    s.push_str("wait 20000\n");
    s
}

fn walk(image: &[u8], mode: usize) -> Vec<String> {
    let mut halts = vec![];
    for entry in 0..=2 {
        for opt in 0..=3 {
            let mut m = cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
            let mut d = Driver::start(&mut m, probe(), 250).unwrap();
            for cmd in parse(&script(mode, entry, opt)).unwrap() {
                if let Err(e) = d.exec(&mut m, &cmd, &mut |_| {}) {
                    halts.push(format!("mode {mode} entry {entry} option {opt}: {e}, pc {:#x}", m.cpu.pc));
                    break;
                }
            }
        }
    }
    halts
}

// The last entry of the panel (PIP: index 4, PBP: index 3) is not walked: it reaches a poll of bit 7 of 0xa02057fb that
// the model never clears.
fn check(mode: usize) {
    let Some(path) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let image = emu_core::dump::read(path).unwrap();
    let halts = walk(&image, mode);
    assert!(halts.is_empty(), "the PIP/PBP route halted: {halts:?}");
}

#[test]
#[ignore = "boots the Dell stock dump and walks 12 PIP/PBP key sequences"]
fn the_pip_pbp_route_pip_small_walks_strict_without_a_halt() {
    check(1);
}

#[test]
#[ignore = "boots the Dell stock dump and walks 12 PIP/PBP key sequences"]
fn the_pip_pbp_route_pip_large_walks_strict_without_a_halt() {
    check(2);
}

#[test]
#[ignore = "boots the Dell stock dump and walks 12 PIP/PBP key sequences"]
fn the_pip_pbp_route_pbp_walks_strict_without_a_halt() {
    check(3);
}
