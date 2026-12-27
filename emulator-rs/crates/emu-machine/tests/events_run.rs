//! Applying a schedule on a machine (no firmware: a made-up board on a nop-sled flash whose tick handler is one
//! `jr r9`). Instruction and tick clocks, every effect kind, determinism, snapshot and restore.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::spr::SR;
use emu_core::{Addr, Width};
use emu_machine::events::{Clock, Schedule};
use emu_machine::{Board, Machine, Session, digest, registers_path};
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

fn schedule(m: &Machine, entries: &[(&str, u64, &str)]) -> Schedule {
    let list: Vec<Value> = entries.iter().map(|(c, at, e)| json!({"at": {*c: at}, "event": e})).collect();
    let text = json!({"schema": "emu.events/1", "events": list}).to_string();
    Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()
}

fn set_time(m: &mut Machine, t: u32) {
    m.map.write(Addr::new(WORD), Width::Word, t).unwrap();
}

fn byte(m: &mut Machine, a: u32) -> u32 {
    m.map.read(Addr::new(a), Width::Byte).unwrap()
}

#[test]
fn an_instruction_event_fires_once_at_the_first_block_boundary_after_its_count() {
    let mut m = machine!();
    let s = schedule(&m, &[("insns", 1000, "plug")]);
    m.attach_events(&s).unwrap();
    m.step(900).unwrap();
    assert!(m.events_fired().is_empty() && m.events_pending() == 1);
    m.step(300).unwrap();
    let fired = m.events_fired();
    assert_eq!(fired.len(), 1);
    assert!(fired[0].icount >= 1000 && fired[0].icount < 1000 + 64 + 500, "{fired:?}");
    assert_eq!((fired[0].clock, fired[0].at), (Clock::Insns, 1000));
    assert_eq!(byte(&mut m, ROW), 0x14, "the rows read back");
    m.step(3000).unwrap();
    assert_eq!(m.events_fired().len(), 1, "once");
}

#[test]
fn tick_events_fire_at_the_tick_boundary_on_virtual_time_from_the_attach() {
    let mut m = machine!();
    set_time(&mut m, 100);
    let s = schedule(&m, &[("ticks", 5, "press"), ("ticks", 8, "unpress"), ("ticks", 9, "clear")]);
    m.attach_events(&s).unwrap();
    // The tick hook of the machine advances the tick word by one per delivered tick.
    let mut seen = Vec::new();
    for _ in 0..12 {
        m.step(500).unwrap();
        seen.push((m.now().unwrap() - 100, m.key()));
    }
    for (elapsed, key) in seen {
        let want = match elapsed {
            5..8 => 0x12,
            8 => 0x10,
            _ => 0,
        };
        assert_eq!(key, want, "elapsed {elapsed}");
    }
    let names: Vec<_> = m.events_fired().into_iter().map(|f| f.event).collect();
    assert_eq!(names, ["press", "unpress", "clear"]);
}

#[test]
fn the_effects_do_what_the_profile_says() {
    let mut m = machine!();
    m.step(10).unwrap();
    m.attach_signal(&emu_devices::inputsignal::displayport_4k60());
    m.attach_events(&Schedule::default()).unwrap();
    assert_eq!(byte(&mut m, ROW), 0x14);
    m.post_event("hold").unwrap();
    assert_eq!((byte(&mut m, ROW), byte(&mut m, ROW + 1)), (0x0b, 0x0a), "level little-endian over the signal row");
    m.post_event("let_go").unwrap();
    assert_eq!(byte(&mut m, ROW), 0x14, "release uncovers the signal row");
    m.post_event("unplug").unwrap();
    assert_eq!(byte(&mut m, ROW), 0);
    m.post_event("ram").unwrap();
    assert_eq!(m.read_memory(0x20_0000, 4).unwrap(), [0x11, 0x22, 0x33, 0x44]);
    m.post_event("press").unwrap();
    m.post_event("unpress").unwrap();
    assert_eq!(m.key(), 0x10);
    assert!(m.post_event("nothing").unwrap_err().to_string().contains("known:"));
}

#[test]
fn a_session_reads_the_key_the_events_set() {
    let mut m = machine!();
    set_time(&mut m, 0);
    let _session = Session::attach(&mut m, true).unwrap();
    m.post_event("press").unwrap();
    assert_eq!(m.key(), 0x12);
    Session::attach(&mut m, true).unwrap();
    assert_eq!(m.key(), 0, "a new session starts with no key held, as before");
}

fn run(entries: &[(&str, u64, &str)]) -> Option<([u8; 32], Vec<emu_machine::events::Fired>, u32)> {
    let mut m = machine()?;
    let s = schedule(&m, entries);
    m.attach_events(&s).unwrap();
    for t in 0..30 {
        set_time(&mut m, t);
        m.step(700).unwrap();
    }
    Some((digest(&m.state_fields_with(false, true)), m.events_fired(), m.key()))
}

#[test]
fn the_same_schedule_twice_gives_the_same_digest_and_log() {
    let entries = [("insns", 3000, "plug"), ("ticks", 4, "press"), ("insns", 9000, "hold"), ("ticks", 20, "clear")];
    let (a, b) = (run(&entries), run(&entries));
    if a.is_none() {
        return;
    }
    assert_eq!(a, b);
    let none = run(&[]).unwrap();
    assert_ne!(a.unwrap().1.len(), none.1.len());
}

fn drive(m: &mut Machine, from: u32, to: u32) {
    for t in from..to {
        set_time(m, t);
        m.step(700).unwrap();
    }
}

fn outcome(m: &mut Machine) -> ([u8; 32], Vec<emu_machine::events::Fired>, u32, u32) {
    (digest(&m.state_fields_with(false, true)), m.events_fired(), m.key(), byte(m, ROW))
}

const MIXED: [(&str, u64, &str); 4] =
    [("ticks", 3, "press"), ("ticks", 6, "hold"), ("insns", 9000, "plug"), ("ticks", 12, "unpress")];

#[test]
fn restoring_a_snapshot_taken_mid_schedule_replays_the_rest_identically() {
    let mut m = machine!();
    let s = schedule(&m, &MIXED);
    m.attach_events(&s).unwrap();
    drive(&mut m, 0, 7);
    assert!(!m.events_fired().is_empty() && m.events_pending() > 0, "the snapshot is taken in the middle");
    let mid = m.snapshot();
    let mid_len = m.events_fired().len();
    drive(&mut m, 7, 20);
    let first = outcome(&mut m);
    assert_eq!(first.1.len(), 4);
    m.restore(&mid).unwrap();
    assert_eq!(m.events_fired().len(), mid_len, "the log came back with the cursor");
    drive(&mut m, 7, 20);
    assert_eq!(outcome(&mut m), first);
}

#[test]
fn a_machine_without_events_snapshots_to_the_same_bytes_as_before() {
    let mut m = machine!();
    drive(&mut m, 0, 3);
    let plain = m.snapshot();
    let s = schedule(&m, &MIXED);
    m.attach_events(&s).unwrap();
    assert!(m.snapshot().len() > plain.len(), "the trailer exists only while a schedule is attached");
    m.detach_events();
    assert_eq!(m.snapshot(), plain);
}

#[test]
fn snapshot_and_schedule_must_agree() {
    let mut m = machine!();
    let s = schedule(&m, &MIXED);
    m.attach_events(&s).unwrap();
    drive(&mut m, 0, 10);
    let with = m.snapshot();
    let mut other = machine!();
    let err = other.restore(&with).unwrap_err().to_string();
    assert!(err.contains("schedule attached"), "{err}");
    let short = schedule(&m, &[("ticks", 3, "press")]);
    other.attach_events(&short).unwrap();
    assert!(other.restore(&with).is_err(), "a cursor past the attached schedule is refused");
    let fresh = machine!();
    let plain = fresh.snapshot();
    drive(&mut m, 0, 5);
    assert!(!m.events_fired().is_empty());
    m.restore(&plain).unwrap();
    assert!(
        m.events_fired().is_empty() && m.events_pending() == 4,
        "an attached schedule starts over on a plain snapshot"
    );
}
