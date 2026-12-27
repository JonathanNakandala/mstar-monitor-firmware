//! Rows on plug events, the DDC classification from the repository data and EDID inspection (S5).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_source::{
    DdcKind, SourceFile, build_edid, classify, embedded_map, inspect, lower_events, preset, preset_names,
};

fn file(board: &str, signals: &str, timeline: &str) -> SourceFile {
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"{board}","devices":{{"pc":{{"kind":"pc","link":"dp"}},"tv":{{"kind":"console","link":"hdmi"}}}},
        "ports":{{"dp1":"pc","hdmi1":"tv","hdmi2":"tv"}},"signals":{signals},"timeline":[{timeline}]}}"#
    );
    SourceFile::parse(&text).unwrap()
}

const SIGNALS: &str =
    r#"{"uhd":{"timing":"cta:97"},"fhd":{"timing":"cta:16","depth":10},"hd":{"timing":"cta:4","depth":12}}"#;

type Post = (u64, String, Option<Vec<(u32, u8)>>);

fn lowered(timeline: &str) -> Vec<Post> {
    let map = embedded_map("dell-up2718q").unwrap().unwrap();
    let l = lower_events(&file("dell-up2718q", SIGNALS, timeline), &map).unwrap();
    l.events.into_iter().map(|p| (p.at, p.event, p.rows)).collect()
}

#[test]
fn a_mode_change_carries_rows_and_returning_to_4k60_restores_them() {
    let t = r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"},
        {"at":{"ticks":10},"do":"mode","port":"dp1","signal":"fhd"},
        {"at":{"ticks":20},"do":"mode","port":"dp1","signal":"uhd"},
        {"at":{"ticks":30},"do":"unplug","port":"dp1"}"#;
    let posts = lowered(t);
    assert_eq!(posts.len(), 4);
    let uhd = posts[0].2.as_ref().unwrap();
    assert_eq!(posts[0].1.as_str(), "source_plug_dp1");
    // The capture h period of a 135 kHz line, 0x82C7: not the constant of the event's fixed rows.
    assert!(uhd.contains(&(0xA026_0880, 0xC7)) && uhd.contains(&(0xA026_0881, 0x82)));
    let rows = posts[1].2.as_ref().unwrap();
    assert!(rows.contains(&(0xA02C_3CD0, 0x98)), "1080p60 htotal 2200 = 0x0898 in the MSA rows");
    assert_eq!((posts[2].1.as_str(), &posts[2].2), ("source_plug_dp1", &posts[0].2), "back to the 4K60 rows");
    assert_eq!(posts[3].1, "source_unplug_dp1");
}

#[test]
fn an_hdmi_source_attaches_the_lock_rows_and_shares_the_overlay_with_dp() {
    let t = r#"{"at":{"ticks":0},"do":"plug","port":"hdmi1","signal":"fhd"},
        {"at":{"ticks":5},"do":"plug","port":"hdmi2","signal":"hd"},
        {"at":{"ticks":10},"do":"plug","port":"dp1","signal":"uhd"},
        {"at":{"ticks":15},"do":"unplug","port":"dp1"},
        {"at":{"ticks":20},"do":"unplug","port":"hdmi1"},
        {"at":{"ticks":25},"do":"unplug","port":"hdmi2"}"#;
    let posts = lowered(t);
    let value = |post: &Post, address: u32| post.2.as_ref().unwrap().iter().find(|r| r.0 == address).map(|r| r.1);
    assert_eq!(value(&posts[0], 0xA02E_6055), Some(5), "10 bit is CD 5 on receiver 0");
    assert_eq!(value(&posts[0], 0xA02E_6455), None, "receiver 1 is not plugged yet");
    assert_eq!(value(&posts[1], 0xA02E_6455), Some(6), "12 bit is CD 6 on receiver 1");
    assert_eq!(value(&posts[1], 0xA02E_6055), Some(5), "receiver 0 stays");
    assert_eq!(value(&posts[1], 0xA02E_04C8), Some(0x88), "the event word is a level on receiver 0");
    assert_eq!(value(&posts[1], 0xA02E_08C8), Some(0x88), "and on receiver 1");
    assert!(posts[2].2.as_ref().unwrap().len() > posts[1].2.as_ref().unwrap().len(), "the DP rows join the union");
    assert_eq!(value(&posts[3], 0xA02C_3CD0), None, "the DP rows leave");
    assert_eq!(value(&posts[3], 0xA02E_6055), Some(5), "the HDMI rows stay");
    assert_eq!(value(&posts[4], 0xA02E_6055), None, "receiver 0 left");
    assert_eq!(value(&posts[4], 0xA02E_6455), Some(6));
    assert_eq!((posts[5].1.as_str(), posts[5].2.is_none()), ("source_unplug_dp1", true), "the last port detaches");
}

#[test]
fn an_8_bit_hdmi_source_serves_the_constant_no_packet_value() {
    let posts = lowered(r#"{"at":{"ticks":0},"do":"plug","port":"hdmi1","signal":"uhd"}"#);
    assert!(posts[0].2.as_ref().unwrap().contains(&(0xA02E_6055, 0)), "CD 0, the value modelled with no source");
}

#[test]
fn the_capture_h_period_is_the_line_period_in_eighths_of_a_12_mhz_count() {
    use emu_source::h_period;
    // 1080p60: 2200 pixels at 148.5 MHz = 14.815 us = 177.8 counts of 12 MHz = 1422 eighths, bit 15 set [I].
    assert_eq!(h_period(2200, 148_500), 0x8000 | 0x58E);
    // 4K60 (VIC 97): 4400 at 594 MHz = 7.407 us = 88.9 counts = 711 eighths.
    assert_eq!(h_period(4400, 594_000), 0x8000 | 0x2C7);
    // The constant 0x8200 the DP rows carried before is 64 counts: 12 MHz / 64 = 187.5 kHz, a readout of 83 and 167 Hz.
    assert_eq!((0x200 + 4) >> 3, 64);
    assert_eq!(h_period(1, 1_000_000), 0x8000 | 0x50, "never below the firmware's validity limit");
}

#[test]
fn armed_latch_bits_become_level_rows_per_byte() {
    use emu_source::arm_rows;
    let rows = arm_rows(&[(0xA02E_04C8, 0x8888), (0xA02E_6004, 0x08), (0xA02E_6004, 0x10), (0xA02E_6008, 0x4000)]);
    let pairs: Vec<(u32, u8)> = rows.iter().map(|r| (r.address, r.value)).collect();
    assert_eq!(pairs, [(0xA02E_04C8, 0x88), (0xA02E_04C9, 0x88), (0xA02E_6004, 0x18), (0xA02E_6009, 0x40)]);
}

#[test]
fn edid_change_pulses_the_cable_events_when_asked() {
    let t = r#"{"at":{"ticks":0},"do":"plug","port":"dp1","signal":"uhd"},
        {"at":{"ticks":100},"do":"edid_change","port":"dp1","preset":"synthetic_fhd","pulse_ticks":50},
        {"at":{"ticks":300},"do":"edid_change","port":"dp1","preset":"synthetic_uhd60"}"#;
    let names: Vec<(u64, String)> = lowered(t).into_iter().map(|p| (p.0, p.1)).collect();
    assert_eq!(
        names,
        [(0, "source_plug_dp1".to_owned()), (100, "cable_unplug_dp1".to_owned()), (150, "cable_plug_dp1".to_owned())]
    );
}

#[test]
fn ddc_messages_are_classified_by_the_repository_data() {
    let k = |board: &str, p: &[u8]| classify(board, p).kind;
    for p in [&[0x01, 0x10][..], &[0x07], &[0xF3, 0, 0]] {
        assert_eq!(k("dell-up2718q", p), DdcKind::Read, "{p:02x?}");
        assert_eq!(k("samsung-odyssey-g5", p), DdcKind::Read, "standard reads need no family");
    }
    assert_eq!(k("dell-up2718q", &[0xF1, 0x44]), DdcKind::Read, "Dell sub 44: F1 only, read-only");
    assert_eq!(k("dell-up2718q", &[0xF0, 0x44]), DdcKind::NoEffect, "the F0 form returns 0 at once");
    assert_eq!(k("dell-up2718q", &[0xF0, 0x10]), DdcKind::Write);
    assert_eq!(k("dell-up2718q", &[0xF1, 0x04]), DdcKind::Write, "F1 04 resets colour and saves");
    assert_eq!(k("dell-up2718q", &[0xCC, 0xA8]), DdcKind::Write, "a register read is not a clearance");
    assert_eq!(k("dell-up2718q", &[0xCC, 0xA7]), DdcKind::Write);
    assert_eq!(k("dell-up2718q", &[0xF1, 0xFF]), DdcKind::Write, "unknown means write");
    assert_eq!(k("dell-up2718q", &[0x03, 0x10, 0, 50]), DdcKind::Write);
    assert_eq!(k("dell-up2718q", &[0x99]), DdcKind::Write);
    assert_eq!(k("dell-up2718q", &[]), DdcKind::Write);
    assert_eq!(k("ktc-m27p20p", &[0xCC, 0x3A]), DdcKind::Read, "a tier 1 read-only reply");
    assert_eq!(k("ktc-m27p20p", &[0xCC, 0xF7]), DdcKind::Write, "flash");
    assert_eq!(k("ktc-m27p20p", &[0xF0, 0x3A]), DdcKind::NoEffect);
    assert_eq!(k("samsung-odyssey-g5", &[0xCC, 0x3A]), DdcKind::Write, "no family: only the standard reads");
    assert_eq!(k("samsung-odyssey-g5", &[0xF1, 0x44]), DdcKind::Write);
}

#[test]
fn the_parse_uses_the_classification_per_board() {
    let doc = |board: &str, payload: &str| {
        format!(
            r#"{{"schema":"emu.source/1","board":"{board}","devices":{{"d":{{"kind":"pc","link":"dp"}}}},"ports":{{"dp1":"d"}},"signals":{{"s":{{"timing":"cta:16"}}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"dp1","signal":"s"}},{{"at":{{"ticks":9}},"do":"ddc","port":"dp1","payload":{payload}}}]}}"#
        )
    };
    SourceFile::parse(&doc("dell-up2718q", r#"["0xF1","0x44"]"#)).unwrap();
    let e = SourceFile::parse(&doc("dell-up2718q", r#"["0xF1","0x04"]"#)).unwrap_err();
    assert!(
        e.path == "$.timeline[1].payload" && e.message.contains("refused") && e.message.contains("F0 first"),
        "{e}"
    );
    let e = SourceFile::parse(&doc("samsung-odyssey-g5", r#"["0xF1","0x44"]"#)).unwrap_err();
    assert!(e.message.contains("no DDC classification"), "{e}");
}

#[test]
fn edids_are_inspected_without_vendor_strings() {
    for name in preset_names() {
        let bytes = build_edid(&preset(name).unwrap()).unwrap();
        let info = inspect(&bytes);
        assert!(info.valid(), "{name}: {:?}", info.lines());
        let text = info.lines().join("\n");
        assert!(!text.contains("SYN") && !text.to_ascii_lowercase().contains("serial"), "{text}");
    }
    let info = inspect(&build_edid(&preset("synthetic_uhd60_hdr").unwrap()).unwrap());
    assert_eq!((info.blocks, info.declared_extensions, info.extension_tags.clone()), (2, 1, vec![2]));
    assert_eq!(info.timings[0], "3840x2160 60.00 Hz 594000 kHz");
    assert_eq!(info.vics, [97, 95, 16]);
    assert!(info.cta_blocks.contains(&"hdmi vendor") && info.cta_blocks.contains(&"hdr static metadata"));
    assert_eq!(info.ycbcr, (true, true));
    let mut bad = build_edid(&preset("synthetic_fhd").unwrap()).unwrap();
    bad[60] ^= 1;
    let info = inspect(&bad);
    assert!(!info.valid() && info.checksums == [false, true], "{:?}", info.lines());
    assert!(!inspect(&bad[..100]).valid() && !inspect(&[]).valid());
}

#[test]
fn lint_new_modules_have_no_flag_key_or_io_words() {
    for (name, text) in [
        ("hdmi.rs", include_str!("../src/hdmi.rs")),
        ("hdmi_pkt.rs", include_str!("../src/hdmi_pkt.rs")),
        ("lower_rows.rs", include_str!("../src/lower_rows.rs")),
        ("ddc_class.rs", include_str!("../src/ddc_class.rs")),
        ("edid_info.rs", include_str!("../src/edid_info.rs")),
    ] {
        let lower = text.to_ascii_lowercase();
        assert!(!lower.contains("protected") && !lower.contains("hdcp"), "{name} mentions the flag or HDCP");
        for banned in ["std::fs", "std::net", "std::process", "std::io", "unsafe"] {
            assert!(!text.contains(banned), "{name} uses {banned}");
        }
    }
}

/// The firmware's Display Info arithmetic (`0x221bf3` and `0x25c6e4`): the count is `(v + 4) >> 3`, the line rate in
/// 100 Hz units `(120000 + h / 2) / h`, the refresh `((line x 1000 + v / 2) / v + 5) / 10`.
fn page_hz(register: u16, vtotal: u32) -> u32 {
    let h = (u32::from(register & 0x3fff) + 4) >> 3;
    let line = (120_000 + h / 2) / h;
    ((line * 1000 + vtotal / 2) / vtotal + 5) / 10
}

#[test]
fn the_dp_rows_of_every_table_timing_read_as_its_refresh_on_the_info_page() {
    use emu_source::{DpLink, DpRate, SignalState, Timing, cta_vics, dmt_ids, dp_rows};
    let names = cta_vics()
        .into_iter()
        .map(|v| format!("cta:{v}"))
        .chain(dmt_ids().into_iter().map(|d| format!("dmt:{d:#04x}")));
    for name in names {
        let t = Timing::named(&name, "t").unwrap();
        let rows = dp_rows(&SignalState::new(t.clone()), &DpLink { rate: DpRate::Hbr2, lanes: 4 }).unwrap();
        let at = |a: u32| rows.iter().find(|r| r.address == a).unwrap().value;
        let register = u16::from_le_bytes([at(0xA026_0880), at(0xA026_0881)]);
        assert_eq!(register, emu_source::h_period(t.htotal, t.pixel_clock_khz), "{name}");
        #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)] // refresh rates are small and positive
        let want = t.refresh_hz().round() as u32;
        assert_eq!(page_hz(register, t.vtotal), want, "{name}");
    }
}
