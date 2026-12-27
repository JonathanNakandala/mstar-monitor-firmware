//! an HDMI source locks the KTC M27P20P and Cooler Master GP27U firmware on both connectors in strict mode,
//! through mode changes (HDR, variable refresh, 4:2:0, audio), an unplug and a replug (ignored tier: boots each image;
//! needs `firmware-library/`, skips with a message when an image is absent). Port records are 0xbc bytes: record 2 is
//! receiver 3 (HDMI1), record 3 receiver 2 (HDMI2). `+0x10` state, `+0x24` flags, `+0x2a` v total, `+0x2c` refresh x 10.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::events::Schedule;
use emu_machine::{Machine, RunEnd, Session, embedded};
use emu_source::{SourceFile, embedded_map, lower_events};
use emu_testkit::repo_file;

const SIGNALS: &str = r#"{
 "uhd": {"timing":"cta:97"},
 "fhd": {"timing":"cta:16","hdr":"hdr10","depth":10,"audio":{"kind":"lpcm","channels":2,"rate_khz":48},
         "vrr":{"kind":"freesync","min_hz":48,"max_hz":60}},
 "deep": {"timing":"cta:97","format":"ycbcr420","depth":10,"hdr":"dolby_vision_flag",
          "audio":{"kind":"nonpcm","channels":2,"rate_khz":48}},
 "slow": {"timing":"cta:95","hdr":"hlg"}
}"#;

/// `(tick to check at, v total, refresh x 10)`; a v total of 0 means "not locked".
const CHECKS: [(u32, u16, u16); 6] = [
    (44_000, 2250, 600),
    (69_000, 1125, 600),
    (94_000, 2250, 600),
    (119_000, 2250, 300),
    (134_000, 0, 0),
    (180_000, 2250, 600),
];

fn machine(id: &str, fragment: &str) -> Option<Machine> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{id}"))?;
    let found = std::fs::read_dir(root)
        .ok()?
        .flatten()
        .map(|e| e.path())
        .find(|p| p.extension().is_some_and(|x| x == "bin") && p.to_string_lossy().contains(fragment));
    let Some(path) = found else {
        eprintln!("skip: no image of {id}");
        return None;
    };
    let mut m = Machine::from_board(&emu_core::dump::read(path).unwrap(), embedded(id).unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 600_000_000).unwrap();
    Some(m)
}

fn run(id: &str, fragment: &str, records: u32, port: &str, index: u32) {
    let Some(mut m) = machine(id, fragment) else { return };
    let timeline: Vec<String> = [
        (0, "plug", "uhd"),
        (45_000, "mode", "fhd"),
        (70_000, "mode", "deep"),
        (95_000, "mode", "slow"),
        (120_000, "unplug", ""),
        (135_000, "plug", "uhd"),
    ]
    .iter()
    .map(|(at, verb, signal)| {
        let signal = if signal.is_empty() { String::new() } else { format!(r#","signal":"{signal}""#) };
        format!(r#"{{"at":{{"ticks":{at}}},"do":"{verb}","port":"{port}"{signal}}}"#)
    })
    .collect();
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"{id}","devices":{{"tv":{{"kind":"console","link":"hdmi"}}}},
        "ports":{{"{port}":"tv"}},"signals":{SIGNALS},"timeline":[{}]}}"#,
        timeline.join(",")
    );
    let map = embedded_map(id).unwrap().unwrap();
    let events = lower_events(&SourceFile::parse(&text).unwrap(), &map).unwrap().events_json(id);
    let schedule = Schedule::parse(&events, &m.board().id, &m.board().events).unwrap();
    m.attach_events(&schedule).unwrap();
    let mut s = Session::attach(&mut m, false).unwrap();
    for (at, vtotal, hz10) in CHECKS {
        let now = s.elapsed(&mut m).unwrap();
        assert_eq!(s.run(&mut m, at - now).unwrap(), RunEnd::Time, "{id} {port} before tick {at}");
        let r = m.read_memory(records + 0xBC * index, 0x30).unwrap();
        let half = |o: usize| u16::from_le_bytes([r[o], r[o + 1]]);
        let got = (r[0x10], r[0x24], half(0x2A), half(0x2C));
        if vtotal == 0 {
            assert_ne!((got.0, got.1), (4, 0x40), "{id} {port}: still locked at tick {at}");
        } else {
            assert_eq!(got, (4, 0x40, vtotal, hz10), "{id} {port} at tick {at}");
        }
    }
}

#[test]
#[ignore = "boots the KTC image twice"]
fn ktc_locks_both_hdmi_connectors_in_strict_mode() {
    for (port, index) in [("hdmi1", 2), ("hdmi2", 3)] {
        run("ktc-m27p20p", "M2720", 0x0039_5754, port, index);
    }
}

#[test]
#[ignore = "boots the GP27U image twice"]
fn gp27u_locks_both_hdmi_connectors_in_strict_mode() {
    for (port, index) in [("hdmi1", 2), ("hdmi2", 3)] {
        run("cooler-master-gp27u", "gp27u_1.45", 0x0039_F764, port, index);
    }
}
