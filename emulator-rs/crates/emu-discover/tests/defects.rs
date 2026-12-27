//! The fixes to the nine defects D1..D9 of an earlier study, on synthetic programs (no vendor bytes).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::*;
use emu_discover::{
    Config, End, History, Model, Options, Overlay, Row, TailState, candidates, discover, next_poll_stop, propose, text,
    to_json,
};
use emu_machine::embedded;

fn addi(rd: u32, ra: u32, imm: i32) -> u32 {
    0xFC00_0000 | rd << 21 | ra << 16 | (imm as u32 & 0xffff)
}

fn opts(steps: u64, poll_stop: u64) -> Options {
    Options {
        cfg: Config { steps, poll_stop },
        use_board_table: false,
        borrow_from: Some(Vec::new()),
        skip_boards: Vec::new(),
        start_table: None,
    }
}

fn pass(img: &[u8], o: &Overlay, steps: u64, poll_stop: u64) -> emu_discover::Report {
    discover(img, embedded("dell-up2718q").unwrap(), o, &opts(steps, poll_stop)).unwrap()
}

/// Poll `*REG & 0x80` until set, then park.
fn bit_poll() -> Vec<u8> {
    let mut w = load_reg();
    w.extend([lbz(4, 3, 0), andi(4, 4, 0x80), sfeqi(4, 0), bf(-12), j(0)]);
    image(&[(START, w)])
}

#[test]
fn d1_a_run_that_stopped_on_a_poll_asks_for_a_larger_poll_limit() {
    let r = pass(&bit_poll(), &Overlay::default(), 5000, 50);
    assert!(matches!(r.run.end, End::PollBlocked { .. }));
    let cfg = Config { steps: 5000, poll_stop: 50 };
    assert_eq!(next_poll_stop(&r, &cfg, 4000), Some(500));
    assert_eq!(next_poll_stop(&r, &Config { poll_stop: 500, ..cfg }, 4000), Some(4000), "capped at the maximum");
    assert_eq!(next_poll_stop(&r, &Config { poll_stop: 4000, ..cfg }, 4000), None, "nothing left to try");
    let t = text(&r);
    assert!(t.contains("stalled:") && t.contains("--poll-stop"), "{t}");
    // A run that used its budget has nothing to retry.
    let done = pass(&bit_poll(), &Overlay::default(), 5000, 1_000_000);
    assert_eq!(done.run.end, End::Budget);
    assert_eq!(next_poll_stop(&done, &cfg, 4000), None);
}

/// Reads `*REG` 100 times in a row at one pc, then goes on and parks.
fn slow_poll() -> Vec<u8> {
    let mut w = load_reg();
    w.extend([ori(5, 0, 100), lbz(4, 3, 0), addi(5, 5, -1), sfnei(5, 0), bf(-12), j(0)]);
    image(&[(START, w)])
}

#[test]
fn d2_a_poll_that_clears_slowly_is_told_apart_from_one_that_never_clears() {
    let r = pass(&slow_poll(), &Overlay::default(), 5000, 1000);
    assert_eq!(r.run.end, End::Budget);
    assert_eq!(r.run.polled_sites, vec![(REG, 0x10c, 100)]);
    assert!(text(&r).contains("polled site: 0xa0f00100 at pc 0x10c read 100 times"), "{}", text(&r));
    assert_eq!(to_json(&r)["run"]["polled_sites"][0]["reads_at_pc"], 100);
    // The same loop with a limit below its length stops on it: it did not clear within that limit.
    let stopped = pass(&slow_poll(), &Overlay::default(), 5000, 50);
    assert!(matches!(stopped.run.end, End::PollBlocked { .. }));
    assert!(stopped.run.polled_sites.is_empty());
}

/// A pass loop of three calls per iteration for 0x7000 iterations, then a closed spin that touches nothing.
fn loop_then_spin() -> Vec<u8> {
    let f = 0x300u32;
    let mut main = load_reg();
    main.push(ori(5, 0, 0x7000)); // 0x108
    main.extend([ori(6, 6, 0); 6]); // L = 0x10c
    main.extend([jal(f as i32 - 0x124), jal(f as i32 - 0x128), jal(f as i32 - 0x12c)]);
    main.extend([addi(5, 5, -1), sfnei(5, 0), bf(0x10c - 0x138), j(0)]);
    let mut img = image(&[(START, main), (f, vec![ori(6, 6, 0), ori(6, 6, 0)])]);
    let at = f as usize + 8;
    img[at..at + 2].copy_from_slice(&JR_R9.to_be_bytes());
    img
}

#[test]
fn d3_a_main_loop_the_application_left_is_still_reported() {
    let r = go(&loop_then_spin(), 2_000_000, 100_000);
    let c = candidates(&r.flow);
    let m: Vec<_> = c.iter().filter(|c| c.hook == "main_loop").collect();
    assert!(m.iter().any(|c| c.address == 0x300), "{c:?}");
    assert!(m.iter().all(|c| c.evidence.contains("found at instruction")), "{m:?}");
}

#[test]
fn d4_the_run_summary_says_parked_for_a_bus_silent_closed_loop() {
    let r = go(&loop_then_spin(), 2_000_000, 100_000);
    assert_eq!(r.tail.state, TailState::Parked);
    assert!(r.tail.distinct_blocks <= 8, "{:?}", r.tail);
    let rep = pass(&loop_then_spin(), &Overlay::default(), 2_000_000, 100_000);
    assert!(text(&rep).contains("end state: parked"), "{}", text(&rep));
    assert_eq!(to_json(&rep)["run"]["tail"]["state"], "parked");
}

#[test]
fn d4_a_poll_that_keeps_touching_registers_is_spinning_and_a_short_run_is_not_judged() {
    let mut w = load_reg();
    w.extend([ori(5, 0, 1), lbz(4, 3, 0), sb(3, 0, 5), j(-8)]);
    let spin = go(&image(&[(START, w)]), 1_500_000, 100_000_000);
    assert_eq!(spin.end, End::Budget);
    assert_eq!(spin.tail.state, TailState::Spinning);
    assert!(spin.tail.last_bus.is_some());
    assert_eq!(go(&bit_poll(), 5000, 1000).tail.state, TailState::Short);
}

#[test]
fn d5_a_stalled_poll_is_not_promised_a_value_it_already_read() {
    let r = go(&bit_poll(), 5000, 50);
    let mut u = r.reads[0].clone();
    assert!(u.stalled);
    u.last_value = 0x80; // the exit value of the loop test
    let p = propose(&u, "stage1");
    assert_eq!((p.model, p.grade, p.needs_review), (Model::Latch, 'U', true));
    assert!(p.evidence.contains("still stalled") && !p.evidence.contains("already leaves"), "{}", p.evidence);
    u.stalled = false;
    let p = propose(&u, "stage1");
    assert_eq!((p.grade, p.needs_review), ('I', false), "a run that did not stall keeps the old claim");
    assert!(p.evidence.contains("already leaves"));
}

fn row(address: u32, grade: char) -> Row {
    Row {
        id: "P0001".into(),
        address,
        access: "r".into(),
        phase: "discover".into(),
        model: "latch".into(),
        arg: 0,
        grade,
        evidence: String::new(),
    }
}

#[test]
fn d6_unmodelled_rows_are_counted_apart_from_resolved_ones() {
    let mut o = Overlay::default();
    o.rows.push(row(REG + 8, 'U'));
    o.rows.push(row(REG + 12, 'I'));
    let r = pass(&slow_poll(), &o, 5000, 1000);
    assert_eq!((r.overlay_rows, r.overlay_unmodelled), (2, 1));
    assert!(text(&r).contains("overlay rows 2 (modelled 1, unmodelled grade U 1)"), "{}", text(&r));
    assert_eq!(to_json(&r)["run"]["overlay_rows_unmodelled"], 1);
}

#[test]
fn d7_the_address_argument_of_a_pm_read_candidate_is_not_called_a_key() {
    let mut main = load_reg();
    main.extend([ori(6, 6, 0); 6]);
    main.extend([jal(0x200 - 0x120), jal(0x200 - 0x124), jal(0x200 - 0x128), j(0x108 - 0x12c)]);
    let mut img =
        image(&[(START, main), (0x200, vec![lbz(4, 3, 12), sb(3, 0, 5), sb(3, 4, 5), lbz(4, 3, 12), lbz(4, 3, 8)])]);
    img[0x214..0x216].copy_from_slice(&JR_R9.to_be_bytes());
    let c = candidates(&go(&img, 3000, 100_000).flow);
    assert!(c.iter().any(|c| c.hook == "pm_read"), "{c:?}");
    assert!(!c.iter().any(|c| c.hook == "pm_key_xdata"), "{c:?}");
    let arg = c.iter().find(|c| c.hook == "pm_read_arg").expect("the argument is still reported");
    assert!(arg.evidence.contains("not a key byte"), "{}", arg.evidence);
}

#[test]
fn d9_history_records_stalls_with_their_poll_limit_and_reads_old_files() {
    let mut o = Overlay::default();
    let h = |instructions, applied: Vec<String>| History { instructions, end: "x".into(), applied, poll_stop: 3000 };
    o.history.push(h(10, vec!["P0001".into()]));
    o.history.push(h(20, Vec::new())); // a stall that applied nothing
    let r = pass(&slow_poll(), &o, 5000, 1000);
    assert_eq!(r.previous, Some(10), "the last run that applied rows");
    let dir = std::env::temp_dir().join(format!("emu_discover_d9_{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("overlay.json");
    o.save(&path).unwrap();
    assert_eq!(Overlay::load(&path).unwrap(), o);
    let old = r#"{"schema": "emu.discover.overlay/1", "rows": [], "history": [{"instructions": 5, "end": "Budget", "applied": ["P0002"]}]}"#;
    std::fs::write(&path, old).unwrap();
    assert_eq!(Overlay::load(&path).unwrap().history[0].poll_stop, 0);
}

#[test]
fn d8_the_report_says_whether_a_pm_peer_is_attached() {
    // The Dell board has no `pm_peer` group: the report says the PM mailbox polls fall back to the latch.
    let r = pass(&slow_poll(), &Overlay::default(), 5000, 1000);
    assert_eq!(r.pm_peer, None);
    assert!(text(&r).contains("pm peer: none (the board profile has no pm_peer group"), "{}", text(&r));
    assert_eq!(to_json(&r)["run"]["pm_peer"], serde_json::Value::Null);
}
