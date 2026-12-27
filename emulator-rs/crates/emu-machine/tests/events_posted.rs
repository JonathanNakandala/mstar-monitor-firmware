//! Events posted on a machine without a schedule: nothing is dropped, and snapshot and restore carry
//! what stays. No firmware: a made-up board on a nop-sled flash whose tick handler is one `jr r9`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::spr::SR;
use emu_core::{Addr, Width};
use emu_machine::events::Schedule;
use emu_machine::{Board, Machine, registers_path};
use emu_testkit::repo_file;
use serde_json::{Value, json};

/// A byte the `DisplayPort` 4K60 rows own.
const ROW: u32 = 0xA02C_1A80;
const SEQ: u32 = 0xA000_7B51;

fn board() -> Board {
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
    let r = "test only: made-up board";
    v["events"] = json!({"status": "proposed", "events": {
        "hold": {"what": "x", "effects": [{"kind": "write", "address": ROW, "value": "0x0a", "width": 1, "mode": "level", "reads": r}]},
        "let_go": {"what": "x", "effects": [{"kind": "release", "address": ROW, "width": 1, "reads": r}]},
        "cycle": {"what": "x", "effects": [{"kind": "write", "address": SEQ, "values": [4, 7], "width": 1, "mode": "sequence", "after": "cycle", "reads": r}]},
        "press": {"what": "x", "effects": [{"kind": "key", "op": "or", "value": 2, "reads": r}]},
        "plug": {"what": "x", "effects": [{"kind": "signal", "action": "attach", "set": "displayport_4k60", "reads": r}]},
    }});
    Board::parse(&v.to_string()).unwrap()
}

fn machine() -> Option<Machine> {
    registers_path()?;
    let mut image = vec![0xABu8; 0x0100_0000];
    image[0x30_0000..0x30_0002].copy_from_slice(&[0x85, 0x29]); // bt.jr r9
    let mut m = Machine::from_board(&image, board()).unwrap();
    m.map.control().set_xip(false);
    m.cpu.sprs.set(SR, 3);
    Some(m)
}

fn byte(m: &mut Machine, a: u32) -> u32 {
    m.map.read(Addr::new(a), Width::Byte).unwrap()
}

fn schedule(m: &Machine, entries: &Value) -> Schedule {
    let text = json!({"schema": "emu.events/1", "events": entries}).to_string();
    Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()
}

#[test]
fn a_level_posted_without_a_schedule_takes_effect_and_is_released() {
    let Some(mut m) = machine() else { return };
    m.post_event("hold").unwrap();
    assert_eq!(byte(&mut m, ROW), 0x0a);
    assert_eq!((m.events_fired().len(), m.events_pending()), (1, 0));
    m.post_event("let_go").unwrap();
    assert_eq!(byte(&mut m, ROW), 0);
}

#[test]
fn a_snapshot_restores_posted_state_on_a_machine_without_a_schedule() {
    let Some(mut m) = machine() else { return };
    let plain = m.snapshot();
    m.post_event("press").unwrap();
    m.detach_events();
    assert_eq!(m.snapshot(), plain, "a key effect needs no event state");
    m.post_event("hold").unwrap();
    m.post_event("cycle").unwrap();
    assert_eq!(byte(&mut m, SEQ), 4);
    let held = m.snapshot();
    let mut other = machine().unwrap();
    other.restore(&held).unwrap();
    assert_eq!(other.snapshot(), held);
    assert_eq!((byte(&mut other, ROW), byte(&mut other, SEQ)), (0x0a, 7));
    other.restore(&plain).unwrap();
    assert_eq!(other.snapshot(), plain, "posted state goes with a snapshot that had none");
    assert_eq!(byte(&mut other, ROW), 0);
}

#[test]
fn attaching_a_schedule_keeps_what_was_posted_and_restore_keeps_the_schedule() {
    let Some(mut m) = machine() else { return };
    m.post_event("hold").unwrap();
    m.post_event("cycle").unwrap();
    let posted = m.snapshot();
    let s = schedule(&m, &json!([{"at": {"insns": 500}, "event": "let_go"}]));
    m.attach_events(&s).unwrap();
    assert_eq!((byte(&mut m, ROW), byte(&mut m, SEQ), m.events_pending()), (0x0a, 4, 1));
    let scheduled = m.snapshot();
    let err = machine().unwrap().restore(&scheduled).unwrap_err().to_string();
    assert!(err.contains("schedule attached"), "an unfired schedule is not taken for posted state: {err}");
    let mut onto_posted = machine().unwrap();
    onto_posted.post_event("hold").unwrap();
    assert!(onto_posted.restore(&scheduled).is_err());
    m.step(1000).unwrap();
    assert_eq!(byte(&mut m, ROW), 0);
    m.restore(&posted).unwrap();
    assert_eq!((byte(&mut m, ROW), m.events_pending()), (0x0a, 1), "the schedule starts over");
    m.step(1000).unwrap();
    assert_eq!(byte(&mut m, ROW), 0);
}

#[test]
fn a_restore_with_the_schedule_of_the_snapshot_crosses_a_later_schedule() {
    let Some(mut m) = machine() else { return };
    let plain = m.snapshot();
    let a = schedule(&m, &json!([{"at": {"insns": 100_000}, "event": "hold"}]));
    m.attach_events(&a).unwrap();
    let under_a = m.snapshot();
    m.attach_events(&Schedule::default()).unwrap();
    m.restore_with_schedule(&under_a, Some(&a)).unwrap();
    assert_eq!((m.attached_schedule(), m.events_pending()), (Some(a.clone()), 1));
    assert_eq!(m.snapshot(), under_a);
    m.restore_with_schedule(&plain, None).unwrap();
    assert_eq!((m.attached_schedule(), m.snapshot()), (None, plain));
}

#[test]
fn a_refused_restore_with_a_schedule_leaves_the_machine_as_it_was() {
    let Some(mut m) = machine() else { return };
    let a = schedule(&m, &json!([{"at": {"insns": 5}, "event": "hold"}]));
    m.attach_events(&a).unwrap();
    let before = m.snapshot();
    let b = schedule(&m, &json!([{"at": {"insns": 9}, "event": "press"}]));
    assert!(m.restore_with_schedule(&before[..before.len() - 1], Some(&b)).is_err());
    assert_eq!((m.attached_schedule(), m.snapshot()), (Some(a), before));
}

#[test]
fn a_schedule_written_as_json_reads_back_the_same() {
    let Some(m) = machine() else { return };
    let s = schedule(
        &m,
        &json!([
            {"at": {"insns": 7}, "event": "cycle", "payload": [1, 2]},
            {"at": {"ticks": 3}, "event": "plug", "rows": [[ROW, 20]]},
        ]),
    );
    assert_eq!(Schedule::parse(&s.to_json(), &m.board().id, &m.board().events).unwrap(), s);
}
