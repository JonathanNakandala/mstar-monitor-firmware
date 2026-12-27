//! On the KTC M27P20 and Cooler Master GP27U (ignored tier: boots about 78M instructions each, then runs tens of
//! thousands of ticks; needs `firmware-library/`, skips with a message when an image is absent). Learn mode: the
//! sibling profiles use the Dell's register table, and a source makes the application read registers it lists no row
//! for. earlier work added a start-bit rule for the KTC and GP27U LUT ports (the held-source wedge is gone, see
//! `events_input_siblings.rs`).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_core::EmuResult;
use emu_machine::events::Schedule;
use emu_machine::{Machine, RunEnd, Session, embedded};
use emu_testkit::repo_file;
use serde_json::json;

struct Family {
    id: &'static str,
    dir: &'static str,
    fragment: &'static str,
}

const KTC: Family = Family { id: "ktc-m27p20p", dir: "ktc-m27p20p", fragment: "M2720" };
const GP27U: Family = Family { id: "cooler-master-gp27u", dir: "cooler-master-gp27u", fragment: "gp27u_1.45" };

fn machine(f: &Family) -> Option<Machine> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{}", f.dir))?;
    let path = std::fs::read_dir(root)
        .ok()?
        .flatten()
        .map(|e| e.path())
        .find(|p| p.extension().is_some_and(|x| x == "bin") && p.to_string_lossy().contains(f.fragment));
    let Some(path) = path else {
        eprintln!("skip: no image {}/{}", f.dir, f.fragment);
        return None;
    };
    let board = embedded(f.id).unwrap();
    let table = board.load_table().ok()?;
    let mut m = Machine::with_board(&emu_core::dump::read(path).unwrap(), table, true, board).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 600_000_000).unwrap();
    Some(m)
}

struct Outcome {
    end: RunEnd,
    standby: Vec<u32>,
    fired: Vec<String>,
}

fn run(m: &mut Machine, entries: &[(u64, &str)], ticks: u32) -> EmuResult<Outcome> {
    let list: Vec<_> = entries.iter().map(|(t, e)| json!({"at": {"ticks": t}, "event": e})).collect();
    let text = json!({"schema": "emu.events/1", "events": list}).to_string();
    let schedule = Schedule::parse(&text, &m.board().id, &m.board().events).unwrap();
    m.attach_events(&schedule).unwrap();
    let mut s = Session::attach(m, false).unwrap();
    let end = s.run(m, ticks)?;
    let fired = m.events_fired().into_iter().map(|f| f.event).collect();
    Ok(Outcome { end, standby: s.standby_calls(), fired })
}

#[test]
#[ignore = "boots the GP27U image and runs 60,000 ticks"]
fn gp27u_without_a_source_never_arrives_at_standby() {
    let Some(mut m) = machine(&GP27U) else { return };
    let r = run(&mut m, &[], 60_000).unwrap();
    assert_eq!((r.end, r.standby.len()), (RunEnd::Time, 0));
}

#[test]
#[ignore = "boots the GP27U image and runs 60,000 ticks"]
fn gp27u_arrives_at_standby_after_a_source_comes_and_goes() {
    let Some(mut m) = machine(&GP27U) else { return };
    let r = run(&mut m, &[(0, "source_plug_dp1"), (8000, "source_unplug_dp1")], 100_000).unwrap();
    assert_eq!(r.fired, ["source_plug_dp1", "source_unplug_dp1"]);
    assert_eq!(r.end, RunEnd::Standby);
    // 79,685 with the default peer; 48,596 on the stub (each posted request now costs a PM round trip, so
    // the application makes fewer passes per tick [I]).
    assert!((78_000..81_000).contains(&r.standby[0]), "arrival at tick {}", r.standby[0]);
}

#[test]
#[ignore = "boots the KTC image and runs 60,000 ticks"]
fn ktc_without_a_source_never_arrives_at_standby() {
    let Some(mut m) = machine(&KTC) else { return };
    let r = run(&mut m, &[], 60_000).unwrap();
    assert_eq!((r.end, r.standby.len()), (RunEnd::Time, 0));
}

#[test]
#[ignore = "boots the KTC image and runs 60,000 ticks"]
fn ktc_with_a_short_source_visit_stays_out_of_standby() {
    let Some(mut m) = machine(&KTC) else { return };
    let r = run(&mut m, &[(0, "source_plug_dp1"), (500, "source_unplug_dp1")], 60_000).unwrap();
    assert_eq!((r.end, r.standby.len(), r.fired.len()), (RunEnd::Time, 0, 2), "[C] no standby in 60,000 ticks");
}

#[test]
#[ignore = "boots the KTC image and runs 40,000 ticks in strict mode"]
fn ktc_with_a_source_held_runs_strict_without_an_unknown_register() {
    // With a source plugged the strict run used to stop at the write of 0xa02c5004 (icount 71,336,243); the
    // graded rows in registers/ktc-m27p20p.source_plugged.registers.json let it run on. With no key the UI byte stays in the idle state 6 (not a lock: keys leave it, see `events_input_siblings.rs`).
    let root = repo_file("firmware-library/mstar/mst9u4/ktc-m27p20p");
    let Some(path) = root.and_then(|r| {
        std::fs::read_dir(r)
            .ok()?
            .flatten()
            .map(|e| e.path())
            .find(|p| p.to_string_lossy().contains("M2720") && p.extension().is_some_and(|x| x == "bin"))
    }) else {
        eprintln!("skip: no KTC image");
        return;
    };
    let mut m = Machine::from_board(&emu_core::dump::read(path).unwrap(), embedded(KTC.id).unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 600_000_000).unwrap();
    let r = run(&mut m, &[(0, "source_plug_dp1")], 40_000).unwrap();
    assert_eq!((r.end, r.fired.as_slice()), (RunEnd::Time, ["source_plug_dp1".to_string()].as_slice()));
    assert_eq!(m.read_memory(0x44_18a4, 1).unwrap()[0], 6, "no key: the UI byte stays in the idle state 6 [C run]");
}

#[test]
#[ignore = "boots the GP27U image and runs 40,000 ticks in strict mode"]
fn gp27u_with_a_source_held_runs_strict_without_an_unknown_register() {
    // the strict run used to stop at 0xa02c5004 (icount 77,168,637); the sidecar (shared) and four U rows
    // in registers/cooler-master-gp27u.source_plugged.registers.json let it run on. Idle UI state 6 again.
    let root = repo_file("firmware-library/mstar/mst9u4/cooler-master-gp27u");
    let Some(path) = root.and_then(|r| {
        std::fs::read_dir(r)
            .ok()?
            .flatten()
            .map(|e| e.path())
            .find(|p| p.to_string_lossy().contains("gp27u_1.45") && p.extension().is_some_and(|x| x == "bin"))
    }) else {
        eprintln!("skip: no GP27U image");
        return;
    };
    let mut m = Machine::from_board(&emu_core::dump::read(path).unwrap(), embedded(GP27U.id).unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 600_000_000).unwrap();
    let r = run(&mut m, &[(0, "source_plug_dp1")], 40_000).unwrap();
    assert_eq!((r.end, r.fired.as_slice()), (RunEnd::Time, ["source_plug_dp1".to_string()].as_slice()));
    assert_eq!(m.read_memory(0x45_068c, 1).unwrap()[0], 6, "no key: the UI byte stays in the idle state 6 [C run]");
}

/// The application's settings pointer (KTC, GP27U). Bit 2 of the byte at +0x38 is set by the default settings and
/// cleared when a source first locks; while it is set, "no signal" shows screen 0x80, which has no standby timer.
const SETTINGS_POINTER: [(&Family, u32); 2] = [(&KTC, 0x39_6814), (&GP27U, 0x3A_0824)];

fn first_signal_byte(m: &Machine, pointer: u32) -> (u32, u8) {
    let at = u32::from_le_bytes(m.read_memory(pointer, 4).unwrap().try_into().unwrap()) + 0x38;
    (at, m.read_memory(at, 1).unwrap()[0])
}

#[test]
#[ignore = "boots the KTC and GP27U images and runs up to 80,000 ticks each"]
fn without_the_first_signal_flag_the_siblings_reach_standby_with_no_source() {
    for (family, pointer) in SETTINGS_POINTER {
        let Some(mut m) = machine(family) else { continue };
        let (at, byte) = first_signal_byte(&m, pointer);
        assert_eq!(byte & 4, 4, "{}: set by the default settings [C run]", family.id);
        m.write_memory(at, &[byte & !4]).unwrap();
        let r = run(&mut m, &[], 80_000).unwrap();
        assert_eq!(r.end, RunEnd::Standby, "{}", family.id);
    }
}

#[test]
#[ignore = "boots the KTC and GP27U images and runs 8,000 ticks each"]
fn a_first_lock_clears_the_first_signal_flag() {
    for (family, pointer) in SETTINGS_POINTER {
        let Some(mut m) = machine(family) else { continue };
        run(&mut m, &[(0, "source_plug_dp1")], 8_000).unwrap();
        assert_eq!(first_signal_byte(&m, pointer).1 & 4, 0, "{}", family.id);
    }
}
