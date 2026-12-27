//! a `DisplayPort` source locks the KTC M27P20P and Cooler Master GP27U firmware on both connectors, in strict
//! mode, and the firmware's port record follows the timing (ignored tier: boots each image; needs `firmware-library/`,
//! skips with a message when an image is absent). Port records are 0xbc bytes: record 0 is receiver 1 (menu label
//! Type-C), record 1 receiver 0 (label DP). `+0x10` state, `+0x24` flags, `+0x2a` v total, `+0x2c` refresh x 10.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::events::Schedule;
use emu_machine::{Machine, RunEnd, Session, embedded};
use emu_source::{SourceFile, embedded_map, lower_events};
use emu_testkit::repo_file;

struct Family {
    id: &'static str,
    fragment: &'static str,
    records: u32,
}

const KTC: Family = Family { id: "ktc-m27p20p", fragment: "M2720", records: 0x0039_5754 };
const GP27U: Family = Family { id: "cooler-master-gp27u", fragment: "gp27u_1.45", records: 0x0039_F764 };

fn machine(f: &Family) -> Option<Machine> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{}", f.id))?;
    let found = std::fs::read_dir(root)
        .ok()?
        .flatten()
        .map(|e| e.path())
        .find(|p| p.extension().is_some_and(|x| x == "bin") && p.to_string_lossy().contains(f.fragment));
    let Some(path) = found else {
        eprintln!("skip: no image of {}", f.id);
        return None;
    };
    let mut m = Machine::from_board(&emu_core::dump::read(path).unwrap(), embedded(f.id).unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 600_000_000).unwrap();
    Some(m)
}

/// Plugs `timing` into `port` at tick 0, runs `ticks` and returns (state, flags, v total, refresh x 10) of record `index`.
fn lock(f: &Family, port: &str, timing: &str, index: u32) -> Option<(u8, u8, u16, u16)> {
    let mut m = machine(f)?;
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"{}","devices":{{"pc":{{"kind":"pc","link":"dp"}}}},"ports":{{"{port}":"pc"}},
        "signals":{{"s":{{"timing":"{timing}"}}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"{port}","signal":"s"}}]}}"#,
        f.id
    );
    let map = embedded_map(f.id).unwrap().unwrap();
    let events = lower_events(&SourceFile::parse(&text).unwrap(), &map).unwrap().events_json(f.id);
    let schedule = Schedule::parse(&events, &m.board().id, &m.board().events).unwrap();
    m.attach_events(&schedule).unwrap();
    let mut s = Session::attach(&mut m, false).unwrap();
    assert_eq!(s.run(&mut m, 30_000).unwrap(), RunEnd::Time);
    let r = m.read_memory(f.records + 0xBC * index, 0x30).unwrap();
    let half = |o: usize| u16::from_le_bytes([r[o], r[o + 1]]);
    Some((r[0x10], r[0x24], half(0x2A), half(0x2C)))
}

#[test]
#[ignore = "boots the KTC image four times"]
fn ktc_locks_both_displayport_connectors_at_the_source_timing() {
    for (port, timing, index, vtotal, hz10) in [
        ("dp1", "cta:97", 0, 2250, 600),
        ("dp2", "cta:97", 1, 2250, 600),
        ("dp1", "cta:16", 0, 1125, 600),
        ("dp2", "cta:95", 1, 2250, 300),
    ] {
        let Some(got) = lock(&KTC, port, timing, index) else { return };
        assert_eq!(got, (4, 0x40, vtotal, hz10), "{port} {timing}");
    }
}

#[test]
#[ignore = "boots the GP27U image twice"]
fn gp27u_locks_both_displayport_connectors() {
    for (port, index) in [("dp1", 0), ("dp2", 1)] {
        let Some(got) = lock(&GP27U, port, "cta:97", index) else { return };
        assert_eq!(got, (4, 0x40, 2250, 600), "{port}");
    }
}
