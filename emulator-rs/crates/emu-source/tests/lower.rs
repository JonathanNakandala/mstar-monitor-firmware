//! Lowering through the board maps, and the safety lints (HDCP flag only, no transport).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_source::{Clock, SourceFile, embedded_map, lower_events, rows_at};

fn file(board: &str, protected: bool, entries: &str) -> SourceFile {
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"{board}","devices":{{"pc":{{"kind":"pc","link":"dp","protected":{protected}}},"tv":{{"kind":"console","link":"hdmi"}}}},
        "ports":{{"dp1":"pc","hdmi1":"tv"}},
        "signals":{{"uhd":{{"timing":"cta:97","protected":{protected}}},"fhd":{{"timing":"cta:16","depth":10,"protected":{protected}}}}},
        "timeline":[{entries}]}}"#
    );
    SourceFile::parse(&text).unwrap()
}

fn plug_unplug() -> &'static str {
    r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"},{"at":{"ticks":8000},"do":"unplug","port":"dp1"}"#
}

fn names(f: &SourceFile, board: &str) -> Vec<(u64, String)> {
    let map = embedded_map(board).unwrap().unwrap();
    lower_events(f, &map).unwrap().events.into_iter().map(|e| (e.at, e.event)).collect()
}

#[test]
fn plug_and_unplug_lower_to_the_existing_events() {
    for board in ["dell-up2718q", "ktc-m27p20p", "cooler-master-gp27u"] {
        let got = names(&file(board, false, plug_unplug()), board);
        assert_eq!(got, [(0, "source_plug_dp1".to_owned()), (8000, "source_unplug_dp1".to_owned())], "{board}");
    }
}

#[test]
fn blank_hotplug_and_regain() {
    let f = file(
        "dell-up2718q",
        false,
        r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"},{"at":{"ticks":9000},"do":"blank","port":"dp1"},
           {"at":{"ticks":9100},"do":"plug","port":"dp1","signal":"uhd"},{"at":{"ticks":20000},"do":"hotplug","port":"dp1","gap_ticks":400}"#,
    );
    let got: Vec<_> = names(&f, "dell-up2718q").into_iter().map(|(a, e)| format!("{a} {e}")).collect();
    assert_eq!(
        got,
        [
            "0 source_plug_dp1",
            "9000 lane_lock_lost_dp1",
            "9100 lane_lock_regained_dp1",
            "20000 source_unplug_dp1",
            "20400 source_plug_dp1"
        ]
    );
}

/// the two `DisplayPort` ports of the Dell each have their own cable and lane lock events (`dp0` is the firmware's DP,
/// `dp1` its mDP), and the labels say so.
#[test]
fn both_dell_displayports_have_their_own_cable_and_lock_events() {
    let map = embedded_map("dell-up2718q").unwrap().unwrap();
    for (port, label, n) in [("dp0", "DP", "dp0"), ("dp1", "mDP", "dp1")] {
        let p = &map.ports[port];
        assert_eq!(p.label.as_deref(), Some(label));
        assert_eq!(p.cable.clone().unwrap(), [format!("cable_unplug_{n}"), format!("cable_plug_{n}")]);
        assert_eq!(p.lock.clone().unwrap(), [format!("lane_lock_lost_{n}"), format!("lane_lock_regained_{n}")]);
    }
    let text = r#"{"schema":"emu.source/1","board":"dell-up2718q","devices":{"pc":{"kind":"pc","link":"dp"}},
        "ports":{"dp0":"pc"},"signals":{"s":{"timing":"cta:97"}},"timeline":[{"at":{"ticks":0},"do":"plug","port":"dp0","signal":"s"},
        {"at":{"ticks":10},"do":"blank","port":"dp0"},{"at":{"ticks":20},"do":"edid_change","port":"dp0","preset":"synthetic_fhd","pulse_ticks":5}]}"#;
    let file = SourceFile::parse(text).unwrap();
    let posted = names(&file, "dell-up2718q");
    let tail: Vec<&str> = posted[1..].iter().map(|p| p.1.as_str()).collect();
    assert_eq!(tail, ["lane_lock_lost_dp0", "cable_unplug_dp0", "cable_plug_dp0"]);
    let rows = rows_at(&file, &map, "dp0", Clock::Ticks, 10).unwrap();
    let lock: Vec<u8> =
        rows.iter().filter(|r| (0xA02C_065C..=0xA02C_065D).contains(&r.address)).map(|r| r.value).collect();
    assert_eq!(lock, [0, 0]);
}

#[test]
fn what_cannot_be_attached_is_an_error_or_a_warning() {
    let map = embedded_map("dell-up2718q").unwrap().unwrap();
    let mode = file(
        "dell-up2718q",
        false,
        r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"},{"at":{"ticks":5},"do":"mode","port":"dp1","signal":"fhd"}"#,
    );
    let l = lower_events(&mode, &map).unwrap();
    let posts: Vec<(u64, &str, Option<usize>)> =
        l.events.iter().map(|p| (p.at, p.event.as_str(), p.rows.as_ref().map(Vec::len))).collect();
    assert_eq!(
        posts,
        [(0, "source_plug_dp1", Some(33)), (5, "source_plug_dp1", Some(33))],
        "the plug and the 1080p60 mode carry rows"
    );
    let hdmi = file("dell-up2718q", false, r#"{"at":{"ticks":0},"do":"plug","port":"hdmi1","signal":"uhd"}"#);
    let l = lower_events(&hdmi, &map).unwrap();
    assert_eq!(l.events.len(), 1, "{:?}", l.warnings);
    // The Dell HDMI ports attach the lock rows: every receiver row and the armed latch bits as level rows.
    let rows = l.events[0].rows.as_ref().expect("rows");
    for pair in [(0xA02E_6055, 0), (0xA02E_04C8, 0x88), (0xA02E_04C9, 0x88), (0xA02E_6004, 0x08), (0xA026_14A1, 0x08)] {
        assert!(rows.contains(&pair), "{pair:x?} missing");
    }
    assert_eq!(
        rows.len(),
        36,
        "the rows of 4K60 RGB 8 bit on receiver 0, three armed latch bytes and two status bytes"
    );
    let other = file("dell-up2718q", false, plug_unplug());
    let ktc = embedded_map("ktc-m27p20p").unwrap().unwrap();
    assert_eq!(lower_events(&other, &ktc).unwrap_err().path, "$.board");
    let hdmi = file("ktc-m27p20p", false, r#"{"at":{"ticks":0},"do":"plug","port":"hdmi1","signal":"uhd"}"#);
    let l = lower_events(&hdmi, &ktc).unwrap();
    assert!(l.warnings.is_empty(), "{:?}", l.warnings);
    let rows = l.events[0].rows.as_ref().unwrap();
    assert!(rows.contains(&(0xA02E_10C8, 0x88)), "receiver 3 event word");
    assert!(rows.contains(&(0xA02E_7328, 0)) && rows.contains(&(0xA02E_7329, 0)), "no pending collector events");
}

#[test]
fn format_fields_without_a_consumer_warn() {
    let map = embedded_map("dell-up2718q").unwrap().unwrap();
    let f = file("dell-up2718q", false, r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"}"#);
    assert!(
        lower_events(&f, &map).unwrap().warnings.is_empty(),
        "the 4K60 8 bit RGB default has nothing to warn about"
    );
    let json = lower_events(&f, &map).unwrap().events_json("dell-up2718q");
    let head = r#"{"board":"dell-up2718q","events":[{"at":{"ticks":0},"event":"source_plug_dp1","rows":[["#;
    assert!(json.starts_with(head) && json.ends_with(r#"]]}],"schema":"emu.events/1"}"#), "{json}");
}

#[test]
fn rows_at_serve_the_state_at_that_time() {
    let map = embedded_map("dell-up2718q").unwrap().unwrap();
    let f = file(
        "dell-up2718q",
        false,
        r#"{"at":{"ticks":10},"do":"plug","port":"dp1","signal":"uhd"},{"at":{"ticks":20},"do":"mode","port":"dp1","signal":"fhd"},{"at":{"ticks":30},"do":"blank","port":"dp1"},{"at":{"ticks":40},"do":"unplug","port":"dp1"}"#,
    );
    let at = |t| rows_at(&f, &map, "dp1", Clock::Ticks, t).unwrap();
    let value = |rows: &[emu_source::Row], a: u32| rows.iter().find(|r| r.address == a).map(|r| r.value);
    assert!(at(9).is_empty());
    assert_eq!(value(&at(10), 0xA02C_3CD0), Some(0x30), "htotal 4400 = 0x1130");
    assert_eq!(value(&at(20), 0xA02C_3CD0), Some(0x98), "htotal 2200 = 0x0898");
    assert_eq!(value(&at(30), 0xA02C_185C), Some(0), "blanked: lane lock nibbles 0");
    assert_eq!(value(&at(30), 0xA02C_3CD0), Some(0x98), "blanked keeps the timing");
    assert!(at(40).is_empty());
    let hdmi = rows_at(&f, &map, "hdmi1", Clock::Ticks, 10).unwrap();
    assert!(hdmi.is_empty());
    let ktc = embedded_map("ktc-m27p20p").unwrap().unwrap();
    let typec = rows_at(&file("ktc-m27p20p", false, plug_unplug()), &ktc, "dp1", Clock::Ticks, 1).unwrap();
    let dell_rows = rows_at(&f, &map, "dp1", Clock::Ticks, 10).unwrap();
    assert_eq!(typec, dell_rows, "receiver 1: the KTC Type-C rows are the Dell's");
}

/// the KTC `DisplayPort` connector (`dp2`) is receiver 0, capture bank `0xA0260400`.
#[test]
fn receiver_0_rows_are_the_receiver_1_rows_moved() {
    let map = embedded_map("ktc-m27p20p").unwrap().unwrap();
    let rows = |port: &str| {
        let text = format!(
            r#"{{"schema":"emu.source/1","board":"ktc-m27p20p","devices":{{"pc":{{"kind":"pc","link":"dp"}}}},
            "ports":{{"{port}":"pc"}},"signals":{{"uhd":{{"timing":"cta:97"}}}},
            "timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"{port}","signal":"uhd"}}]}}"#
        );
        rows_at(&SourceFile::parse(&text).unwrap(), &map, port, Clock::Ticks, 1).unwrap()
    };
    let (one, zero) = (rows("dp1"), rows("dp2"));
    let at = |a: u32| zero.iter().find(|r| r.address == a).map(|r| r.value);
    assert_eq!((one.len(), at(0xA000_2388), at(0xA02C_0881)), (zero.len(), Some(4), Some(4)));
    assert_eq!((at(0xA02C_3AD0), at(0xA026_047C), at(0xA026_0481)), (Some(0x30), Some(0xCA), Some(0x82)));
    assert!(zero.iter().all(|r| !one.iter().any(|o| o.address == r.address)), "no row is shared");
}

#[test]
fn the_protected_flag_never_reaches_a_row_or_an_event() {
    let map = embedded_map("dell-up2718q").unwrap().unwrap();
    let entries = r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"},{"at":{"ticks":50},"do":"blank","port":"dp1"},{"at":{"ticks":60},"do":"unplug","port":"dp1"}"#;
    let (off, on) = (file("dell-up2718q", false, entries), file("dell-up2718q", true, entries));
    assert!(on.protected_flag("dp1", "uhd") && !off.protected_flag("dp1", "uhd"), "the flag is kept and shown");
    assert_eq!(lower_events(&off, &map).unwrap(), lower_events(&on, &map).unwrap());
    for t in [0, 10, 50, 60] {
        assert_eq!(
            rows_at(&off, &map, "dp1", Clock::Ticks, t).unwrap(),
            rows_at(&on, &map, "dp1", Clock::Ticks, t).unwrap()
        );
    }
}

#[test]
fn lint_no_protected_or_hdcp_in_lowering_code_or_maps() {
    for (name, text) in [
        ("dp.rs", include_str!("../src/dp.rs")),
        ("lower.rs", include_str!("../src/lower.rs")),
        ("map.rs", include_str!("../src/map.rs")),
    ] {
        let lower = text.to_ascii_lowercase();
        assert!(!lower.contains("protected") && !lower.contains("hdcp"), "{name} mentions the flag or HDCP");
    }
    for (name, text) in [
        ("dell", include_str!("../../../data/boards/dell-up2718q.source.json")),
        ("ktc", include_str!("../../../data/boards/ktc-m27p20p.source.json")),
        ("gp27u", include_str!("../../../data/boards/cooler-master-gp27u.source.json")),
    ] {
        let lower = text.to_ascii_lowercase();
        assert!(!lower.contains("protected") && !lower.contains("hdcp"), "{name} source map mentions the flag or HDCP");
    }
}

#[test]
fn lint_the_crate_has_no_transport_or_io() {
    assert_eq!(
        include_str!("../Cargo.toml").split("[dependencies]").nth(1).unwrap().split("[lints]").next().unwrap().trim(),
        "serde_json.workspace = true"
    );
    for (name, text) in [
        ("action_parse.rs", include_str!("../src/action_parse.rs")),
        ("lower.rs", include_str!("../src/lower.rs")),
        ("file.rs", include_str!("../src/file.rs")),
        ("map.rs", include_str!("../src/map.rs")),
        ("timeline.rs", include_str!("../src/timeline.rs")),
    ] {
        for banned in ["std::fs", "std::net", "std::process", "std::io", "unsafe"] {
            assert!(!text.contains(banned), "{name} uses {banned}");
        }
    }
}
