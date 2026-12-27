//! On the KTC M27P20 and Cooler Master GP27U: key events (what the key scan makes of each button-byte value) and
//! the power key, then the KTC standby after a source visit now that the LUT-port start bit clears (ignored tier: boots
//! about 78M instructions each; needs `firmware-library/`, skips with a message when an image is absent).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::events::Schedule;
use emu_machine::{Machine, RunEnd, Session, embedded};
use emu_testkit::repo_file;
use serde_json::json;

struct Family {
    id: &'static str,
    fragment: &'static str,
    /// Key index byte (8 = none, 9 = ignore) and UI state byte of the key scan.
    key_index: u32,
    /// UI state byte (6 = idle with a source), and what each key reaches with a source: (event, UI state) [C run].
    ui: u32,
    menu: &'static [(&'static str, u8)],
    /// Tick from which a power key reaches the key scan without a source (KTC with the default peer: the application
    /// is busy with the front-end requests until about tick 30,000..50,000; a key at 30,000 is lost).
    bare_key_at: u64,
}

const KTC_MENU: &[(&str, u8)] = &[("key_press_raw_04", 0x1b), ("key_press_raw_08", 0x1c), ("key_press_exit", 0x18)];
const GP27U_MENU: &[(&str, u8)] = &[("key_press_raw_04", 0x28), ("key_press_raw_08", 0x1b), ("key_press_raw_02", 0x16)];

const KTC: Family = Family {
    id: "ktc-m27p20p",
    fragment: "M2720",
    key_index: 0x44_1996,
    ui: 0x44_18a4,
    menu: KTC_MENU,
    bare_key_at: 50_000,
};
const GP27U: Family = Family {
    id: "cooler-master-gp27u",
    fragment: "gp27u_1.45",
    key_index: 0x45_0782,
    ui: 0x45_068c,
    menu: GP27U_MENU,
    bare_key_at: 14_000,
};

fn machine(f: &Family) -> Option<Machine> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{}", f.id))?;
    let path = std::fs::read_dir(root)
        .ok()?
        .flatten()
        .map(|e| e.path())
        .find(|p| p.extension().is_some_and(|x| x == "bin") && p.to_string_lossy().contains(f.fragment));
    let Some(path) = path else {
        eprintln!("skip: no image for {}", f.id);
        return None;
    };
    let board = embedded(f.id).unwrap();
    let table = board.load_table().ok()?;
    let mut m = Machine::with_board(&emu_core::dump::read(path).unwrap(), table, true, board).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 600_000_000).unwrap();
    Some(m)
}

struct Seen {
    end: RunEnd,
    keys: Vec<u8>,
    ui: Vec<u8>,
    standby: Option<u32>,
}

/// Runs the events (event ticks) for `ticks`, sampling the key index and the UI state every 50 ticks.
fn run(m: &mut Machine, snap: &[u8], f: &Family, entries: &[(u64, &str)], ticks: u32) -> Seen {
    m.restore(snap).unwrap();
    let list: Vec<_> = entries.iter().map(|(t, e)| json!({"at": {"ticks": t}, "event": e})).collect();
    let text = json!({"schema": "emu.events/1", "events": list}).to_string();
    m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
    let mut s = Session::attach(m, false).unwrap();
    let mut seen = Seen { end: RunEnd::Time, keys: vec![], ui: vec![], standby: None };
    for _ in 0..ticks / 50 {
        seen.end = s.run(m, 50).unwrap();
        seen.keys.push(m.read_memory(f.key_index, 1).unwrap()[0]);
        seen.ui.push(m.read_memory(f.ui, 1).unwrap()[0]);
        if seen.end != RunEnd::Time {
            break;
        }
    }
    seen.standby = s.standby_calls().first().copied();
    seen
}

/// The sampled values without repeats, for failure messages.
fn distinct(samples: &[u8]) -> Vec<u8> {
    let mut v = samples.to_vec();
    v.dedup();
    v
}

fn each_family(test: impl Fn(&Family, &mut Machine, &[u8])) {
    for f in [&KTC, &GP27U] {
        if let Some(mut m) = machine(f) {
            let snap = m.snapshot();
            test(f, &mut m, &snap);
        }
    }
}

#[test]
#[ignore = "boots both images and runs tens of thousands of ticks"]
fn the_power_key_reaches_the_standby_routine_without_a_source_and_on_the_ktc_with_one() {
    each_family(|f, m, snap| {
        let bare = [(f.bare_key_at, "key_press_power"), (f.bare_key_at + 5000, "key_release_all")];
        let p = run(m, snap, f, &bare, 30_000 + f.bare_key_at as u32 - 14_000);
        assert_eq!(p.end, RunEnd::Standby, "{}: no source", f.id);
        let with = [(0, "source_plug_dp1"), (14_000, "key_press_power"), (30_000, "key_release_all")];
        let w = run(m, snap, f, &with, 70_000);
        // KTC: standby 16,653 ticks (same on the stub and the default peer). GP27U: standby 26,078 on the default
        // peer; on the stub its held rows left the UI in state 6 (no lock) and the key did nothing in 70,000 ticks.
        assert_eq!(w.end, RunEnd::Standby, "{}: with a source", f.id);
        let none = run(m, snap, f, &[], 30_000);
        assert_eq!((none.end, none.standby), (RunEnd::Time, None), "{}: no key, no standby", f.id);
    });
}

#[test]
#[ignore = "boots both images and runs tens of thousands of ticks"]
fn the_key_scan_maps_the_button_bytes_to_its_key_indexes() {
    each_family(|f, m, snap| {
        // Value to key index, from the scan's branches (KTC 0x26d3a7..0x26d3e2, GP27U twin).
        for (event, index) in [("key_press_raw_10", 3u8), ("key_press_raw_20", 5), ("key_press_raw_40", 6)] {
            let entries = [(14_000, event), (14_800, "key_release_all")];
            let seen = run(m, snap, f, &entries, 17_000);
            assert!(seen.keys.contains(&index), "{}: {event} should reach key index {index}: {:?}", f.id, seen.keys);
        }
        let idle = run(m, snap, f, &[], 17_000);
        assert!(idle.keys.iter().all(|k| *k >= 8), "{}: no key, no index below 8: {:?}", f.id, idle.keys);
    });
}

#[test]
#[ignore = "boots the KTC image and runs about 60,000 ticks"]
fn ktc_reaches_standby_after_a_source_comes_and_goes() {
    // With the LUT-port start bit clearing, the application no longer wedges at 0x24dad7 while a source is held.
    let Some(mut m) = machine(&KTC) else { return };
    let snap = m.snapshot();
    let held = run(&mut m, &snap, &KTC, &[(0, "source_plug_dp1")], 12_000);
    assert_eq!((held.end, held.standby), (RunEnd::Time, None), "a source held 12,000 ticks no longer wedges");
    let gone = [(0, "source_plug_dp1"), (8000, "source_unplug_dp1")];
    let r = run(&mut m, &snap, &KTC, &gone, 90_000);
    assert_eq!(r.end, RunEnd::Standby);
    // 76,376 with the default peer, 53,169 on the stub: each posted request waits for the PM's front-end
    // round trip, so the application makes fewer main-loop passes per tick and the same pass count arrives later [I].
    assert!(r.standby.is_some_and(|t| (74_000..79_000).contains(&t)), "arrival at tick {:?}", r.standby);
}

#[test]
#[ignore = "boots both images and runs about 50,000 ticks per key"]
fn with_a_source_the_menu_keys_leave_the_idle_state_6_for_their_ui_states() {
    // KTC and GP27U: UI state 6 is "source present, OSD closed", not a lock. A key must be held about
    // 6,000 ticks with a source (the scan accepts a value read twice, 0x19 timer counts apart), so each key is held
    // 30,000 ticks. A KTC press that starts in ticks 13,000..14,400 is never accepted (cause [U]), so the presses
    // start at 20,000. The states differ per family: the GP27U menu order is not the KTC's [C run].
    each_family(|f, m, snap| {
        let idle = run(m, snap, f, &[(0, "source_plug_dp1")], 40_000);
        assert!(idle.ui.contains(&6), "{}: a source with no key settles in state 6: {:?}", f.id, distinct(&idle.ui));
        for (event, state) in f.menu {
            let entries = [(0, "source_plug_dp1"), (20_000, *event), (50_000, "key_release_all")];
            let seen = run(m, snap, f, &entries, 60_000);
            assert!(
                seen.ui.contains(state),
                "{}: {event} should reach UI state {state:#x}: ui {:?} keys {:?}",
                f.id,
                distinct(&seen.ui),
                distinct(&seen.keys)
            );
            assert!(!idle.ui.contains(state), "{}: {state:#x} is not reached without a key", f.id);
        }
    });
}
