//! An HDMI source locks the Dell firmware through `emu run --source` rows only. Default tier: the sidecar
//! `dell-up2718q.hdmi_lock.registers.json` (graded, noted, disjoint from the other sidecars, no protected bank of the
//! policy's hard list). Ignored tier (boots the stock dump, skips without it): strict runs of HDMI sources to the picture.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use std::collections::BTreeSet;

const DIR: &str = "emulator-rs/data/boards/registers/";

fn rows(file: &str) -> serde_json::Map<String, serde_json::Value> {
    let path = emu_testkit::repo_file(&format!("{DIR}{file}")).unwrap();
    serde_json::from_str::<serde_json::Value>(&std::fs::read_to_string(path).unwrap())
        .unwrap()
        .as_object()
        .unwrap()
        .clone()
}

fn addr(a: &str) -> u32 {
    u32::from_str_radix(a.trim_start_matches("0x"), 16).unwrap()
}

#[test]
fn the_sidecar_rows_are_graded_noted_and_disjoint_from_the_other_sidecars() {
    let mine = rows("dell-up2718q.hdmi_lock.registers.json");
    assert!(mine.len() > 200, "{}", mine.len());
    for (a, r) in &mine {
        assert!(r["grade"] == "I" && !r["note"].as_str().unwrap().is_empty(), "{a}");
        assert!(r["note"].as_str().unwrap().contains("Not HDCP, key, mailbox, Secure R2 or PM key"), "{a}");
    }
    for other in [
        "dell-up2718q.input_select.registers.json",
        "dell-up2718q.menu_walk.registers.json",
        "dell-up2718q.pbp.registers.json",
        "dell-up2718q.pbp_swap.registers.json",
    ] {
        let theirs: BTreeSet<String> = rows(other).keys().cloned().collect();
        for a in mine.keys() {
            assert!(!theirs.contains(a), "{a} is also in {other}");
        }
    }
}

#[test]
fn no_row_is_in_a_bank_the_policy_refuses_by_name() {
    // The hard list: the HDCP 2 mailbox bank 0x1033 (handles 0x103300..0x1033ff) and three single handles.
    let refused = |a: u32| {
        let h = (a - 0xA000_0000).div_ceil(2);
        (0x10_3300..0x10_3400).contains(&h) || [0x10_0e80, 0x10_0544, 0x10_054c].contains(&h)
    };
    for a in rows("dell-up2718q.hdmi_lock.registers.json").keys() {
        assert!(!refused(addr(a)), "{a}");
    }
}

#[test]
fn only_the_dell_profile_lists_the_sidecar() {
    let dell = emu_machine::embedded("dell-up2718q").unwrap().load_table().unwrap();
    assert!(dell.get(0xa02e_04c8).unwrap().access.allows(emu_bus::Kind::Write), "the ack write of the event word");
    let ktc = emu_machine::embedded("ktc-m27p20p").unwrap().load_table().unwrap();
    assert!(ktc.get(0xa02e_6100).is_none());
}

mod firmware {
    use emu_machine::cache::{self, BootTarget};
    use emu_machine::events::Schedule;
    use emu_machine::{Machine, Session};
    use emu_source::{SourceFile, embedded_map, lower_events};

    const UI: u32 = 0x46_E088;
    const PORT_RECORDS: u32 = 0x3B_EF14;

    fn word(m: &Machine, a: u32) -> u32 {
        let b = m.read_memory(a, 4).unwrap();
        u32::from_le_bytes([b[0], b[1], b[2], b[3]])
    }

    /// Plugs `signal` on `port`, runs 24,000 ticks strict, returns (UI byte, port record state, +0x1c low byte, +0x22).
    fn lock(image: &[u8], port: &str, signal: &str, record: u32) -> (u8, u32, u32, u32) {
        let link = if port == "dp1" { "dp" } else { "hdmi" };
        let text = format!(
            r#"{{"schema":"emu.source/1","board":"dell-up2718q","devices":{{"d":{{"kind":"pc","link":"{link}"}}}},"ports":{{"{port}":"d"}},
            "signals":{{"s":{signal}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"{port}","signal":"s"}}]}}"#
        );
        let mut m = cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
        let f = SourceFile::parse(&text).unwrap();
        let map = embedded_map(&f.board).unwrap().unwrap();
        let json = lower_events(&f, &map).unwrap().events_json(&map.board);
        m.attach_events(&Schedule::parse(&json, &m.board().id, &m.board().events).unwrap()).unwrap();
        let mut s = Session::attach(&mut m, false).unwrap();
        s.run(&mut m, 24_000).expect("strict: no unknown register");
        let rec = |o| word(&m, PORT_RECORDS + 0x60 * record + o);
        (m.read_memory(UI, 1).unwrap()[0], rec(8), rec(0x1c) & 0xff, rec(0x22) & 0xffff)
    }

    #[test]
    #[ignore = "boots the Dell stock dump and runs 24,000 ticks per source"]
    fn hdmi_sources_reach_the_picture_with_the_refresh_of_the_timing() {
        let Some(p) = emu_testkit::repo_file("firmware-library/UP2718Q-full-1.bin") else { return };
        let image = emu_core::dump::read(p).unwrap();
        // (port, signal, port record of the window port, expected vrate in 0.1 Hz)
        let cases = [
            ("hdmi1", r#"{"timing":"cta:16"}"#, 2, 600),
            ("hdmi1", r#"{"timing":"cta:97"}"#, 2, 600),
            ("hdmi1", r#"{"timing":"cta:95"}"#, 2, 300),
            (
                "hdmi1",
                r#"{"timing":"cta:97","format":"ycbcr420","depth":10,"hdr":"hdr10","colorimetry":"bt2020"}"#,
                2,
                600,
            ),
            ("hdmi2", r#"{"timing":"cta:16"}"#, 3, 600),
            ("hdmi2", r#"{"timing":"cta:97","format":"ycbcr420"}"#, 3, 600),
        ];
        for (port, signal, record, vrate) in cases {
            let got = lock(&image, port, signal, record);
            assert_eq!(got, (0x10, 4, 0x40, vrate), "{port} {signal}");
        }
    }
}
