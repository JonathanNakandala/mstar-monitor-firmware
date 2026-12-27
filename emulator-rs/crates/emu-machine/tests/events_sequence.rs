//! The `sequence` write mode of `emu.events/1` (a register that returns a list of values, one per read). No
//! firmware: a made-up board on a nop-sled flash (as `events_run.rs`). Parsing and its errors, the read semantics (hold,
//! cycle, release, widths, replacement, early release), the schedule `payload` override, and snapshot and restore.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::spr::SR;
use emu_core::{Addr, Width};
use emu_machine::events::Schedule;
use emu_machine::{After, Board, Effect, Machine, registers_path};
use emu_testkit::repo_file;
use serde_json::{Value, json};

const DATA: u32 = 0xA02C_1A80; // a byte of the Dell table (the LG profile uses 0xa0007b51)
const R: &str = "test only: made-up board";

#[allow(clippy::needless_pass_by_value)]
fn seq(extra: Value) -> Value {
    let mut e =
        json!({"kind": "write", "mode": "sequence", "address": DATA, "width": 1, "values": [4, "0xf4", 7], "reads": R});
    e.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
    json!({"what": "x", "effects": [e]})
}

fn events() -> Value {
    json!({
        "hold": seq(json!({})),
        "cycle": seq(json!({"after": "cycle"})),
        "once": seq(json!({"after": "release"})),
        "wide": seq(json!({"width": 2, "order": "big", "values": ["0x1234", "0x5678"]})),
        "other": seq(json!({"values": [9, 8]})),
        "ram": {"what": "x", "effects": [{"kind": "write", "address": "0x200000", "value": 1, "width": 1, "mode": "once", "reads": R}]},
        "stop": {"what": "x", "effects": [{"kind": "release", "address": DATA, "width": 1, "reads": R}]},
    })
}

fn board_with(events: &Value) -> Result<Board, String> {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    let mut v: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    v["interrupt"]["handler"] = json!("0x300000");
    v["interrupt"]["tick_word"] = json!(0x30_0100);
    for (i, key) in ["delay_busy", "delay_ms", "assert", "flash_read", "main_loop", "standby", "pm_read", "module_load"]
        .into_iter()
        .enumerate()
    {
        v["hooks"][key] = json!(0x30_0200 + 0x100 * i as u32);
    }
    v["events"] = json!({"status": "proposed", "events": events});
    Board::parse(&v.to_string()).map_err(|e| e.to_string())
}

fn machine() -> Option<Machine> {
    registers_path()?;
    let mut image = vec![0xABu8; 0x0100_0000];
    image[0x30_0000..0x30_0002].copy_from_slice(&[0x85, 0x29]);
    let mut m = Machine::from_board(&image, board_with(&events()).unwrap()).unwrap();
    m.map.control().set_xip(false);
    m.cpu.sprs.set(SR, 3);
    m.attach_events(&Schedule::default()).unwrap();
    Some(m)
}

macro_rules! machine {
    () => {
        match machine() {
            Some(m) => m,
            None => return,
        }
    };
}

fn reads(m: &mut Machine, n: usize) -> Vec<u32> {
    (0..n).map(|_| m.map.read(Addr::new(DATA), Width::Byte).unwrap()).collect()
}

#[test]
fn a_sequence_effect_parses_with_its_fields() {
    let b = board_with(&events()).unwrap();
    let e = &b.events.events;
    assert!(matches!(&e["hold"].effects[0].effect,
        Effect::Sequence { address: DATA, width: 1, after: After::Hold, values, .. } if values == &[4, 0xf4, 7]));
    assert!(matches!(e["cycle"].effects[0].effect, Effect::Sequence { after: After::Cycle, .. }));
    assert!(matches!(e["once"].effects[0].effect, Effect::Sequence { after: After::Release, .. }));
    assert!(matches!(e["wide"].effects[0].effect, Effect::Sequence { width: 2, .. }));
}

#[test]
fn sequence_errors_name_the_field() {
    if registers_path().is_none() {
        return;
    }
    for (extra, want) in [
        (json!({"values": []}), "$.events.events.e.effects[0].values: 1 to 256 values"),
        (json!({"values": [256]}), "values[0]: does not fit 1 byte(s)"),
        (json!({"after": "loop"}), "effects[0].after: \"hold\", \"cycle\" or \"release\""),
        (json!({"width": 3}), "effects[0].width: 1, 2 or 4 bytes"),
        (json!({"order": "mixed"}), "effects[0].order"),
        (json!({"value": 4}), "unknown key \"value\""),
        (json!({"colour": 1}), "unknown key \"colour\""),
        (json!({"reads": " "}), "effects[0].reads: cite the firmware code"),
    ] {
        let err = board_with(&json!({"e": seq(extra)})).unwrap_err();
        assert!(err.contains(want), "{want}: {err}");
    }
    let mut no_values = seq(json!({}));
    no_values["effects"][0].as_object_mut().unwrap().remove("values");
    assert!(board_with(&json!({"e": no_values})).unwrap_err().contains("values"));
    let long = vec![1; 257];
    assert!(board_with(&json!({"e": seq(json!({"values": long}))})).unwrap_err().contains("1 to 256"));
}

#[test]
fn reads_return_the_list_in_order_and_hold_the_last_value() {
    let mut m = machine!();
    assert_eq!(reads(&mut m, 2), [0, 0], "before the event the byte reads as the latch");
    m.post_event("hold").unwrap();
    assert_eq!(reads(&mut m, 6), [4, 0xf4, 7, 7, 7, 7]);
}

#[test]
fn cycle_starts_again_and_release_ends_after_the_last_value() {
    let mut m = machine!();
    m.post_event("cycle").unwrap();
    assert_eq!(reads(&mut m, 7), [4, 0xf4, 7, 4, 0xf4, 7, 4]);
    m.post_event("once").unwrap();
    assert_eq!(reads(&mut m, 5), [4, 0xf4, 7, 0, 0], "a new event restarts the list; the last read ends it");
}

#[test]
fn the_release_effect_ends_a_sequence_early_and_a_new_event_replaces_it() {
    let mut m = machine!();
    m.post_event("hold").unwrap();
    assert_eq!(reads(&mut m, 2), [4, 0xf4]);
    m.post_event("stop").unwrap();
    assert_eq!(reads(&mut m, 2), [0, 0]);
    m.post_event("hold").unwrap();
    m.post_event("other").unwrap();
    assert_eq!(reads(&mut m, 3), [9, 8, 8]);
}

#[test]
fn a_wide_sequence_reads_whole_values_and_lanes_in_memory_order() {
    let mut m = machine!();
    m.post_event("wide").unwrap();
    // Big order: memory bytes 12 34 at DATA, DATA+1; a half-word load reads them little-endian (register layout).
    assert_eq!(m.map.read(Addr::new(DATA), Width::Half).unwrap(), 0x3412);
    assert_eq!(m.map.read(Addr::new(DATA), Width::Half).unwrap(), 0x7856);
    assert_eq!(m.map.read(Addr::new(DATA), Width::Half).unwrap(), 0x7856, "hold");
    m.post_event("wide").unwrap();
    assert_eq!(m.map.read(Addr::new(DATA), Width::Byte).unwrap(), 0x12, "a byte read of the first lane");
    assert_eq!(m.map.read(Addr::new(DATA + 1), Width::Byte).unwrap(), 0x34, "the last lane takes the element");
    assert_eq!(m.map.read(Addr::new(DATA), Width::Byte).unwrap(), 0x56);
}

#[test]
fn a_schedule_payload_replaces_the_values_of_a_width_1_sequence_only() {
    let mut m = machine!();
    let text = |event: &str| {
        json!({"schema": "emu.events/1", "events": [{"at": {"insns": 100}, "event": event, "payload": [4, 0xf4, 2, 0]}]})
            .to_string()
    };
    let s = Schedule::parse(&text("cycle"), &m.board().id, &m.board().events).unwrap();
    m.attach_events(&s).unwrap();
    m.step(300).unwrap();
    assert_eq!(reads(&mut m, 5), [4, 0xf4, 2, 0, 4]);
    for event in ["wide", "ram"] {
        let err = Schedule::parse(&text(event), &m.board().id, &m.board().events).unwrap_err().to_string();
        assert!(err.contains("has no ddc effect to take a payload"), "{event}: {err}");
    }
}

#[test]
fn a_cursor_in_the_middle_survives_snapshot_and_restore_and_a_fresh_machine_installs_the_port() {
    let mut m = machine!();
    let plain = m.snapshot();
    m.post_event("cycle").unwrap();
    assert_eq!(reads(&mut m, 2), [4, 0xf4]);
    let mid = m.snapshot();
    assert_eq!(reads(&mut m, 3), [7, 4, 0xf4]);
    m.restore(&mid).unwrap();
    assert_eq!(reads(&mut m, 3), [7, 4, 0xf4], "the cursor came back");
    let mut fresh = machine!();
    fresh.restore(&mid).unwrap();
    assert_eq!(reads(&mut fresh, 3), [7, 4, 0xf4], "a machine that never ran an event serves the sequence");
    m.restore(&plain).unwrap();
    assert_eq!(m.snapshot(), plain, "no sequence, no section: the snapshot bytes are as before");
    assert_eq!(reads(&mut m, 2), [0, 0], "a snapshot without a sequence ends it");
}
