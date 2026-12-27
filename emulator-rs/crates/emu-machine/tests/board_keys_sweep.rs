//! What starts the Samsung G5 application mode engine, and what the LG 28MQ780 key frame does once it arrives.
//!
//! Default tier: the Samsung `source_present` / `source_absent` events are one level write each at the connector-detect
//! GPIO input `0xa000095c`; LG models the serial line status `0xa0201328` and its sidecar lists the registers the key
//! handler touches. Ignored tier (needs the git-ignored firmware library, skips when an image is absent): Samsung 1005.3
//! and 1012.1, `source_present` starts the engine (the mode word goes 0 to 1 and no key moves it before that) and key
//! presses then move it (1, 0x1b, 1, 0x1c); LG, with the gate byte open the id reaches the decoder, the UI event ring
//! moves and the id 8 leaves persistent state bytes behind, with every id running on the strict table.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_machine::{Effect, Machine, Mode, RunEnd, Session, embedded};
use emu_testkit::repo_file;
use serde_json::{Value, json};

#[test]
fn samsung_source_events_are_one_gpio_level_write() {
    let b = embedded("samsung-odyssey-g5").unwrap();
    for (event, want) in [("source_present", 1), ("source_absent", 0)] {
        let effects = &b.events.events[event].effects;
        assert_eq!(effects.len(), 1, "{event}");
        match &effects[0].effect {
            Effect::Write { address, value, width, mode, .. } => {
                assert_eq!((*address, *value, *width, *mode), (0xa000_095c, want, 1, Mode::Level), "{event}");
            }
            other => panic!("{event}: not a level write: {other:?}"),
        }
        assert!(effects[0].reads.contains("[C"), "{}", effects[0].reads);
        assert!(event != "source_present" || effects[0].reads.contains("0x216aac"));
    }
}

#[test]
fn lg_models_the_serial_line_status_and_the_key_handler_registers() {
    for id in ["lg-28mq780", "samsung-odyssey-g5"] {
        let b = embedded(id).unwrap();
        assert!(b.fixed_reads.contains(&(0xa020_1328, 0x60)), "{id}: THRE and TEMT");
    }
    let sidecar =
        std::fs::read_to_string(repo_file("emulator-rs/data/boards/registers/lg-28mq780.registers.json").unwrap())
            .unwrap();
    let rows: Value = serde_json::from_str(&sidecar).unwrap();
    for addr in ["0xa0000940", "0xa02e0838", "0xa0007d14", "0xa02408a0"] {
        assert_eq!(rows[addr]["grade"], "U", "{addr}: a latch row with an honest grade");
    }
}

fn image(dir: &str, fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}"))?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains(fragment) && name.contains("update-image") && e.path().extension().is_some_and(|x| x == "bin")
        {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no image {fragment}");
    None
}

/// Boots to the main loop, attaches `events` and runs `calls` slices of 100 ticks; each slice samples the `watch`
/// addresses (`(address, length)`, little-endian value) and the elapsed virtual ticks.
fn run(img: &[u8], board: &str, events: &[Value], calls: usize, watch: &[(u32, usize)]) -> Vec<(u32, Vec<u32>)> {
    let mut m: Machine = cache::booted(img, board, &BootTarget::MAIN_LOOP).unwrap();
    let text = json!({"schema": "emu.events/1", "events": events}).to_string();
    m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
    let mut s = Session::attach(&mut m, false).unwrap();
    let mut seen = vec![];
    for _ in 0..calls {
        assert_eq!(s.run(&mut m, 100).unwrap(), RunEnd::Time);
        let vals = watch
            .iter()
            .map(|(a, n)| m.read_memory(*a, *n).unwrap().iter().rev().fold(0u32, |v, b| (v << 8) | u32::from(*b)))
            .collect();
        seen.push((s.elapsed(&mut m).unwrap(), vals));
    }
    seen
}

fn at(ticks: u32, event: &str) -> Value {
    json!({"at": {"ticks": ticks}, "event": event})
}

/// The distinct consecutive values of column `col`.
fn changes(seen: &[(u32, Vec<u32>)], col: usize) -> Vec<u32> {
    let mut out: Vec<u32> = vec![];
    for (_, v) in seen {
        if out.last() != Some(&v[col]) {
            out.push(v[col]);
        }
    }
    out
}

fn samsung_engine(fragment: &str, mode_word: u32) {
    let Some(img) = image("samsung-odyssey-g5-lc34g55t", fragment) else { return };
    // Eight presses 2,000 ticks apart, each held 500: codes 0f, 0f, 0f, 04, 08, 0c, 0f, 10.
    let mut keys = vec![];
    for (i, code) in ["0f", "0f", "0f", "04", "08", "0c", "0f", "10"].into_iter().enumerate() {
        let t = 3000 + 2000 * i as u32;
        keys.push(at(t, &format!("key_press_code_{code}")));
        keys.push(at(t + 500, "key_release_all"));
    }
    let mut with_source = vec![at(100, "source_present")];
    with_source.extend(keys.iter().cloned());
    let word = [(mode_word, 4)];
    // The source alone starts the engine within about 1,500 virtual ticks (mode 1); it then cycles 1 and 0x1c by
    // itself and never reaches 0x1b [C run].
    let idle = run(&img, "samsung-odyssey-g5", &[at(100, "source_present")], 200, &word);
    assert_eq!(changes(&idle, 0)[..3], [0, 1, 0x1c], "{fragment}");
    assert!(idle.iter().find(|(_, v)| v[0] == 1).is_some_and(|(el, _)| *el < 3000), "{fragment}");
    assert!(!changes(&idle, 0).contains(&0x1b));
    // With the key sequence the first press requests 0x1b (only a key does) [C run].
    let keyed = run(&img, "samsung-odyssey-g5", &with_source, 200, &word);
    let first_1b = keyed.iter().position(|(_, v)| v[0] == 0x1b).unwrap_or_else(|| panic!("{fragment}: {keyed:?}"));
    assert!(keyed[first_1b].0 >= 3000 && keyed[first_1b - 1].0 < 4000, "{fragment}: the first press is at 3,000");
    // Without the source the keys do nothing to the engine: it starts by itself after about 110,000 virtual ticks (a
    // time-out, the first mode being 0x1c) and 0x1b never appears [C run].
    let nosrc = run(&img, "samsung-odyssey-g5", &keys, 200, &word);
    assert!(!changes(&nosrc, 0).contains(&0x1b), "{fragment}");
    assert!(nosrc.iter().filter(|(_, v)| v[0] != 0).all(|(el, _)| *el > 100_000), "{fragment}: no early start");
}

#[test]
#[ignore = "boots the Samsung 1005.3 image to its main loop twice"]
fn samsung_1005_source_starts_the_engine_and_keys_move_its_mode() {
    samsung_engine("1005.3", 0x4c_ebe4);
}

#[test]
#[ignore = "boots the Samsung 1012.1 image to its main loop twice"]
fn samsung_1012_source_starts_the_engine_and_keys_move_its_mode() {
    samsung_engine("1012.1", 0x4d_1f44);
}

// LG watch columns: decoder out byte, gate byte, ring head and tail of the UI event queue, 0x538fc0, 0x5437b8.
const LG: [(u32, usize); 6] =
    [(0x42_83cc, 1), (0x54_4a3a, 1), (0x54_40ac, 1), (0x54_40ad, 1), (0x53_8fc0, 1), (0x54_37b8, 4)];

fn lg_press(id: u8, hold: bool) -> Vec<Value> {
    let mut e = vec![json!({"at": {"ticks": 40000}, "event": "key_press_ir", "payload": [4, 0xf4, id, 0]})];
    if !hold {
        e.push(at(42000, "key_release_all"));
    }
    e
}

#[test]
#[ignore = "boots the LG 3.03 image to its main loop three times"]
fn lg_key_id_reaches_the_ui_queue_with_the_gate_open_and_id_8_leaves_state() {
    let Some(img) = image("lg-28mq780", "lg-28mq780_3.03") else { return };
    let none = run(&img, "lg-28mq780", &[], 120, &LG);
    let last = |s: &[(u32, Vec<u32>)]| s.last().unwrap().1.clone();
    assert_eq!(last(&none)[..2], [0xff, 1], "no key: decoder idle, gate open by itself");
    assert_eq!(last(&none)[4..], [0, 0]);
    // Id 1 held: the id reaches the decoder after the gate opened, messages go through the ring (head and tail move
    // together: posted and consumed), no persistent state byte is set.
    let one = run(&img, "lg-28mq780", &lg_press(1, true), 120, &LG);
    assert_eq!(last(&one)[..2], [1, 1]);
    assert!(changes(&one, 2).len() >= 3 && one.iter().all(|(_, v)| v[2] == v[3] || v[2].abs_diff(v[3]) < 3));
    assert_eq!(last(&one)[4..], [0, 0], "id 1 sets no state");
    // Id 8 pressed and released: the handler runs 0x261951 and sets 0x538fc0 and 0x5437b8 [C run].
    let eight = run(&img, "lg-28mq780", &lg_press(8, false), 120, &LG);
    assert_eq!(last(&eight)[4..], [1, 2], "id 8 leaves the state bytes set");
    assert!(changes(&eight, 0).contains(&8), "the decoder saw id 8: {:?}", changes(&eight, 0));
}

#[test]
#[ignore = "boots the LG 3.03 image to its main loop; long (about two minutes)"]
fn lg_every_key_id_runs_on_the_strict_table() {
    let Some(img) = image("lg-28mq780", "lg-28mq780_3.03") else { return };
    let mut events = vec![];
    for (i, id) in [8u8, 0x44, 0x48, 0x40, 0x41, 1, 4].into_iter().enumerate() {
        let t = 40000 + 6000 * i as u32;
        events.push(json!({"at": {"ticks": t}, "event": "key_press_ir", "payload": [4, 0xf4, id, 0]}));
        events.push(at(t + 3000, "key_release_all"));
    }
    let seen = run(&img, "lg-28mq780", &events, 400, &LG[..1]);
    assert_eq!(changes(&seen, 0), [0xff, 8, 0xff, 0x44, 0xff, 0x48, 0xff, 0x40, 0xff, 0x41, 0xff, 1, 0xff, 4, 0xff]);
}
