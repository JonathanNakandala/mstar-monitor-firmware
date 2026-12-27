//! With PIP or PBP on, OK on the last panel entry (the video swap [I]) polled bit 7 of `0xa02057f9` (handle
//! 0x102bfd, page 0x1c) for ever: a table-port write strobe the model latched. The Dell profile device `swap-port-start`
//! (`self-clear`) clears it and the sidecar `registers/dell-up2718q.pbp_swap.registers.json` lists the rows after it.
//! Default tier: the sidecar parses, is in the Dell table, overlaps no other sidecar. Ignored tier (skips without the
//! stock dump): PIP Small, PIP Large and PBP walk the last entry strict, no halt, no stuck guard.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::{Driver, Probe, parse};
use emu_machine::cache::{self, BootTarget};
use emu_machine::embedded;
use emu_testkit::repo_file;
use std::collections::BTreeSet;

const SWAP: &str = include_str!("../../../data/boards/registers/dell-up2718q.pbp_swap.registers.json");
const OTHERS: [&str; 3] = [
    include_str!("../../../data/boards/registers/dell-up2718q.input_select.registers.json"),
    include_str!("../../../data/boards/registers/dell-up2718q.menu_walk.registers.json"),
    include_str!("../../../data/boards/registers/dell-up2718q.pbp.registers.json"),
];

/// The `"0x..."` keys at the start of a row line.
fn addresses(text: &str) -> BTreeSet<u32> {
    text.lines()
        .filter_map(|l| l.trim_start().strip_prefix("\"0x"))
        .filter_map(|l| u32::from_str_radix(l.split('"').next()?, 16).ok())
        .collect()
}

#[test]
fn the_swap_sidecar_is_graded_in_the_table_and_overlaps_no_other_sidecar() {
    let mine = addresses(SWAP);
    assert!(!mine.is_empty());
    // Two rows widen the read-only counter bytes to written (the load merge takes the union); no other overlap.
    let widened: BTreeSet<u32> = BTreeSet::from([0xa020_578c, 0xa020_578d]);
    let overlap: BTreeSet<u32> = OTHERS.iter().flat_map(|o| addresses(o)).filter(|a| mine.contains(a)).collect();
    assert_eq!(overlap, widened, "overlaps another sidecar beyond the widened rows");
    let table = embedded("dell-up2718q").unwrap().load_table().unwrap();
    for a in &mine {
        assert!(table.get(*a).is_some(), "{a:#x} is not in the Dell table");
    }
    assert!(SWAP.lines().filter(|l| l.contains("\"0x")).all(|l| l.contains("\"grade\": \"I\"") && l.contains("note")));
}

#[test]
fn the_dell_profile_clears_the_swap_port_strobe() {
    let b = embedded("dell-up2718q").unwrap();
    let d = b.devices.iter().find(|d| d.id == "swap-port-start").expect("the swap port strobe device");
    assert_eq!((d.kind.as_str(), d.model.as_str()), ("boot-stub", "self-clear:0xa02057f9,0xa02057e9:0x80"));
}

fn probe() -> Probe {
    Probe { ui_state: Some(0x46_e088), page_var: Some(0x46_e134), focus_word: Some(0x3f_e22c), names: vec![] }
}

/// The route of the report: PIP/PBP menu, mode `mode` (1 PIP small, 2 PIP large, 3 PBP), apply, reopen the panel, OK on
/// panel entry `entry`, then on option `opt` of whatever opens.
fn script(mode: usize, entry: usize, opt: usize) -> String {
    let mut s = String::from("plug\nwait 10000\ntap ok 300 3000\ntap ok 300 3000\n");
    s.push_str(&"tap down 300 3000\n".repeat(4));
    s.push_str("tap ok 300 8000\ntap ok 300 3000\n");
    s.push_str(&"tap down 300 3000\n".repeat(mode));
    s.push_str("tap ok 300 20000\nwait 30000\ntap ok 300 3000\ntap ok 300 3000\ntap ok 300 8000\n");
    s.push_str(&"tap down 300 3000\n".repeat(entry));
    s.push_str("tap ok 300 3000\n");
    s.push_str("wait 40000\n");
    s.push_str(&"tap down 300 3000\n".repeat(opt));
    s.push_str("tap ok 300 20000\nwait 40000\n");
    s.push_str(&"tap back 300 3000\n".repeat(4));
    s.push_str("wait 20000\n");
    s
}

fn walk(image: &[u8], mode: usize) -> Vec<String> {
    let entry = if mode == 3 { 3 } else { 4 };
    let mut halts = vec![];
    for opt in 0..=3 {
        let mut m = cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
        let mut d = Driver::start(&mut m, probe(), 250).unwrap();
        for cmd in parse(&script(mode, entry, opt)).unwrap() {
            if let Err(e) = d.exec(&mut m, &cmd, &mut |_| {}) {
                halts.push(format!(
                    "mode {mode} entry {entry} option {opt}: {e}, pc {:#x}, r3 {:#x} r4 {:#x} r9 {:#x}",
                    m.cpu.pc, m.cpu.r[3], m.cpu.r[4], m.cpu.r[9]
                ));
                break;
            }
        }
    }
    halts
}

fn check(mode: usize) {
    let Some(path) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let image = emu_core::dump::read(path).unwrap();
    let halts = walk(&image, mode);
    assert!(halts.is_empty(), "the swap walk halted or got stuck: {halts:?}");
}

#[test]
#[ignore = "boots the Dell stock dump and walks 4 PIP/PBP swap sequences"]
fn the_last_panel_entry_pip_small_walks_strict_without_a_halt_or_a_stuck_guard() {
    check(1);
}

#[test]
#[ignore = "boots the Dell stock dump and walks 4 PIP/PBP swap sequences"]
fn the_last_panel_entry_pip_large_walks_strict_without_a_halt_or_a_stuck_guard() {
    check(2);
}

#[test]
#[ignore = "boots the Dell stock dump and walks 4 PIP/PBP swap sequences"]
fn the_last_panel_entry_pbp_walks_strict_without_a_halt_or_a_stuck_guard() {
    check(3);
}

/// The access letters (`r`, `w`) the Dell sidecars together give `addr`, if any lists it.
fn sidecar_access(addr: u32) -> Option<String> {
    let key = format!("\"{addr:#x}\"");
    let all: Vec<String> = [SWAP, OTHERS[0], OTHERS[1], OTHERS[2]]
        .iter()
        .flat_map(|t| t.lines())
        .filter(|l| l.trim_start().starts_with(&key))
        .filter_map(|l| Some(l.split("\"access\": \"").nth(1)?.split('"').next()?.to_owned()))
        .collect();
    (!all.is_empty()).then(|| all.concat())
}

/// Learn mode on the Dell table plus the sidecars: the registers the swap route touches that no table lists (empty once
/// the sidecar is complete). Prints address, read, written.
fn learn(mode: usize) {
    let Some(path) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let image = emu_core::dump::read(path).unwrap();
    let base = embedded("dell-up2718q").unwrap().load_table().unwrap();
    let (mut stops, mut unlisted) = (vec![], std::collections::BTreeSet::new());
    {
        let board = embedded("dell-up2718q").unwrap();
        let mut m = emu_machine::Machine::with_board(&image, board.load_table().unwrap(), true, board).unwrap();
        let at = m.main_loop().unwrap();
        m.run_until(&[at], 400_000_000).unwrap();
        let mut d = Driver::start(&mut m, probe(), 250).unwrap();
        let entry = if mode == 3 { 3 } else { 4 };
        for cmd in parse(&script(mode, entry, 0)).unwrap() {
            if let Err(e) = d.exec(&mut m, &cmd, &mut |_| {}) {
                stops.push(format!("mode {mode}: {e}"));
                break;
            }
        }
        let used = m.used_registers();
        for (a, rd, wr) in &used {
            if let Some(acc) = sidecar_access(*a)
                && ((*rd && !acc.contains('r')) || (*wr && !acc.contains('w')))
            {
                unlisted.insert(format!("{a:#x} used r={rd} w={wr} but listed {acc}"));
            }
        }
        for r in m.learned_rows().into_iter().filter(|r| base.get(r.address).is_none()) {
            let (rd, wr) = used.iter().find(|u| u.0 == r.address).map_or((false, false), |u| (u.1, u.2));
            unlisted.insert(format!("{:#x} r={rd} w={wr} zero={}", r.address, r.assumed_zero));
        }
    }
    eprintln!("stops: {stops:?}\nunlisted: {unlisted:#?}");
    assert!(stops.is_empty() && unlisted.is_empty());
}

#[test]
#[ignore = "boots the Dell stock dump in learn mode and walks the swap route"]
fn learn_lists_no_unlisted_register_on_the_pip_small_swap_route() {
    learn(1);
}

#[test]
#[ignore = "boots the Dell stock dump in learn mode and walks the swap route"]
fn learn_lists_no_unlisted_register_on_the_pip_large_swap_route() {
    learn(2);
}

#[test]
#[ignore = "boots the Dell stock dump in learn mode and walks the swap route"]
fn learn_lists_no_unlisted_register_on_the_pbp_swap_route() {
    learn(3);
}
