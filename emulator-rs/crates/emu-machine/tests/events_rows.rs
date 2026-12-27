//! The `rows` key of an `emu.events/1` entry (a machine event hook that attaches computed rows). Same made-up board
//! as `events_run.rs`; no firmware.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::spr::SR;
use emu_core::{Addr, Width};
use emu_machine::events::Schedule;
use emu_machine::{Board, Machine, registers_path};
use emu_testkit::repo_file;
use serde_json::{Value, json};

const WORD: u32 = 0x30_0100;
/// `bt.jr r9`.
const JR_R9: [u8; 2] = [0x85, 0x29];
/// A byte the `DisplayPort` 4K60 rows own (rx1 link rate code, reads 0x14 when attached).
const ROW: u32 = 0xA02C_1A80;

fn effects() -> Value {
    let r = "test only: made-up board";
    json!({
        "plug": {"what": "x", "effects": [{"kind": "signal", "action": "attach", "set": "displayport_4k60", "reads": r}]},
        "unplug": {"what": "x", "effects": [{"kind": "signal", "action": "detach", "set": "displayport_4k60", "reads": r}]},
        "press": {"what": "x", "effects": [{"kind": "key", "op": "or", "value": 0x12, "reads": r}]},
        "unpress": {"what": "x", "effects": [{"kind": "key", "op": "andnot", "value": 0x02, "reads": r}]},
        "clear": {"what": "x", "effects": [{"kind": "key", "op": "set", "value": 0, "reads": r}]},
        "ram": {"what": "x", "effects": [{"kind": "write", "address": "0x200000", "value": "0x11223344", "width": 4, "order": "big", "mode": "once", "reads": r}]},
        "hold": {"what": "x", "effects": [{"kind": "write", "address": ROW, "value": "0x0a0b", "width": 2, "mode": "level", "reads": r}]},
        "let_go": {"what": "x", "effects": [{"kind": "release", "address": ROW, "width": 2, "reads": r}]},
    })
}

fn board() -> Board {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    let mut v: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    v["interrupt"]["handler"] = json!("0x300000");
    v["interrupt"]["tick_word"] = json!(WORD);
    v["interrupt"]["instructions_per_tick"] = json!(500);
    // As the test does: the hook addresses of the Dell are moved off the flash the sled stands in for.
    for (i, key) in ["delay_busy", "delay_ms", "assert", "flash_read", "main_loop", "standby", "pm_read", "module_load"]
        .into_iter()
        .enumerate()
    {
        v["hooks"][key] = json!(0x30_0200 + 0x100 * i as u32);
    }
    v["events"] = json!({"status": "proposed", "events": effects()});
    Board::parse(&v.to_string()).unwrap()
}

fn machine() -> Option<Machine> {
    registers_path()?;
    let mut image = vec![0xABu8; 0x0100_0000];
    image[0x30_0000..0x30_0002].copy_from_slice(&JR_R9);
    let mut m = Machine::from_board(&image, board()).unwrap();
    m.map.control().set_xip(false);
    m.cpu.sprs.set(SR, 3);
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

fn parse(m: &Machine, entries: &Value) -> Result<Schedule, String> {
    let text = json!({"schema": "emu.events/1", "events": entries}).to_string();
    Schedule::parse(&text, &m.board().id, &m.board().events).map_err(|e| e.to_string())
}

fn byte(m: &mut Machine, a: u32) -> u32 {
    m.map.read(Addr::new(a), Width::Byte).unwrap()
}

#[test]
fn rows_are_accepted_only_on_a_signal_attach_event_and_must_be_register_bytes() {
    let m = machine!();
    let ok = json!([{"at": {"insns": 10}, "event": "plug", "rows": [[ROW, 0x55], [ROW + 1, 3]]}]);
    assert!(parse(&m, &ok).is_ok());
    let cases = [
        (json!([{"at": {"insns": 1}, "event": "press", "rows": [[ROW, 1]]}]), "no signal attach effect"),
        (json!([{"at": {"insns": 1}, "event": "unplug", "rows": [[ROW, 1]]}]), "no signal attach effect"),
        (json!([{"at": {"insns": 1}, "event": "plug", "rows": []}]), "1 to 4096 rows"),
        (json!([{"at": {"insns": 1}, "event": "plug", "rows": [[ROW, 256]]}]), "$.events[0].rows[0]"),
        (json!([{"at": {"insns": 1}, "event": "plug", "rows": [[0x1000, 1]]}]), "0xA0000000"),
        (json!([{"at": {"insns": 1}, "event": "plug", "rows": [[ROW]]}]), "$.events[0].rows[0]"),
        (json!([{"at": {"insns": 1}, "event": "plug", "rows": 5}]), "expected an array"),
    ];
    for (entries, want) in cases {
        let e = parse(&m, &entries).unwrap_err();
        assert!(e.contains(want), "{e}");
    }
}

#[test]
fn an_entry_with_rows_attaches_them_instead_of_the_fixed_set() {
    let mut m = machine!();
    let s = parse(&m, &json!([{"at": {"insns": 10}, "event": "plug", "rows": [[ROW, 0x55]]}])).unwrap();
    m.attach_events(&s).unwrap();
    m.step(100).unwrap();
    assert_eq!(byte(&mut m, ROW), 0x55);
    assert_eq!(byte(&mut m, 0xA02C_3CC0), 0, "the fixed rows were not attached");
    let plain = parse(&m, &json!([{"at": {"insns": 10}, "event": "plug"}])).unwrap();
    let mut m2 = machine!();
    m2.attach_events(&plain).unwrap();
    m2.step(100).unwrap();
    assert_eq!((byte(&mut m2, ROW), byte(&mut m2, 0xA02C_3CC0)), (0x14, 0xCD), "no rows: the 4K60 set, as before");
}

#[test]
fn a_second_entry_replaces_the_rows_and_a_snapshot_keeps_them() {
    let mut m = machine!();
    let entries = json!([
        {"at": {"insns": 10}, "event": "plug", "rows": [[ROW, 0x55]]},
        {"at": {"insns": 400}, "event": "plug", "rows": [[ROW, 0x66], [ROW + 1, 2]]},
        {"at": {"insns": 800}, "event": "unplug"}]);
    let s = parse(&m, &entries).unwrap();
    m.attach_events(&s).unwrap();
    m.step(500).unwrap();
    assert_eq!((byte(&mut m, ROW), byte(&mut m, ROW + 1)), (0x66, 2));
    let snap = m.snapshot();
    let mut again = machine!();
    again.attach_events(&s).unwrap();
    again.restore(&snap).unwrap();
    assert_eq!(byte(&mut again, ROW), 0x66, "the rows come back with the signal rows of the snapshot");
    again.step(600).unwrap();
    assert_eq!(byte(&mut again, ROW), 0, "the unplug still fires after a restore");
}
