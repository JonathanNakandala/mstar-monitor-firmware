//! `emu board events` and `--events FILE`. No firmware: a synthetic flash is enough for the checks that fail
//! before the boot (a bad file is refused, with exit 2, before any instruction runs).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{code, emu, emu_dell, have_registers, scratch, stderr_of, stdout, synthetic_flash};

#[test]
fn board_events_lists_the_events_with_the_code_each_effect_cites() {
    let o = emu(&["board", "events", "dell-up2718q"]);
    assert_eq!(code(&o), 0);
    let text = stdout(&o);
    assert!(text.starts_with("board dell-up2718q: 21 events"), "{text}");
    for want in [
        "source_plug_dp1",
        "source_unplug_dp1",
        "key_press_menu",
        "[reads: ",
        "0x2112e6",
        "inputs: cable: ",
        "lane: lane_lock_lost_dp0",
        "key_press_power",
    ] {
        assert!(text.contains(want), "{want}");
    }
    let ktc = stdout(&emu(&["board", "events", "ktc-m27p20p"]));
    assert!(
        ktc.contains("source_plug_dp1")
            && ktc.contains("key_press_exit")
            && ktc.contains("key_press_power")
            && !ktc.contains("key_press_menu"),
        "{ktc}"
    );
    let none = stdout(&emu(&["board", "events", "hp-u28"]));
    assert!(none.starts_with("board hp-u28: 0 events"), "{none}");
}

#[test]
fn an_unknown_board_is_a_usage_error() {
    assert_eq!(code(&emu(&["board", "events", "no-such-board"])), 2);
}

fn run_with(dir: &std::path::Path, events: &str) -> std::process::Output {
    let flash = synthetic_flash(dir);
    let file = dir.join("events.json");
    std::fs::write(&file, events).unwrap();
    emu_dell(&["run", flash.to_str().unwrap(), "--ticks", "10", "--limit", "1000", "--events", file.to_str().unwrap()])
}

#[test]
fn a_bad_events_file_is_refused_before_the_boot_and_names_the_field() {
    if !have_registers() {
        return;
    }
    let dir = scratch("events_bad");
    let cases = [
        (r#"{"schema":"emu.events/1","events":[{"at":{"ticks":1},"event":"warp"}]}"#, "$.events[0].event"),
        (
            r#"{"schema":"emu.events/1","events":[{"at":{"ticks":1,"insns":1},"event":"key_press_menu"}]}"#,
            "$.events[0].at",
        ),
        (r#"{"schema":"emu.events/9","events":[]}"#, "$.schema"),
        (r#"{"schema":"emu.events/1","events":[],"extra":1}"#, "unknown key \"extra\""),
        ("{", "events file"),
    ];
    for (text, want) in cases {
        let o = run_with(&dir, text);
        assert_eq!(code(&o), 2, "{text}");
        assert!(stderr_of(&o).contains(want), "{want} in {}", stderr_of(&o));
    }
}

#[test]
fn a_good_file_is_accepted_and_the_run_then_stops_for_its_own_reasons() {
    if !have_registers() {
        return;
    }
    let dir = scratch("events_ok");
    let o = run_with(&dir, r#"{"schema":"emu.events/1","events":[{"at":{"ticks":1},"event":"key_press_menu"}]}"#);
    assert_eq!(code(&o), 1, "the nop flash never reaches the application: an emulation stop, not a usage error");
}

#[test]
fn events_needs_ticks() {
    let o = emu(&["run", "x.bin", "--steps", "10", "--events", "e.json"]);
    assert_eq!(code(&o), 2);
}
