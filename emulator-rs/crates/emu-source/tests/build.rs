//! Timing tables, the DP receiver rows, synthetic EDID and the per-board maps.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_source::{
    Clock, DpLink, DpRate, EdidSpec, SignalState, SourceFile, SourceMap, Timing, block_checksum_ok, build_edid,
    cta_vics, dmt_ids, dp_rows, embedded_map, embedded_map_ids, firmware_pixel_clock_10khz, firmware_refresh_hz,
    preset, preset_names, summarize,
};

fn all_timings() -> Vec<Timing> {
    let c = cta_vics().into_iter().map(|v| Timing::named(&format!("cta:{v}"), "t").unwrap());
    c.chain(dmt_ids().into_iter().map(|v| Timing::named(&format!("dmt:{v}"), "t").unwrap())).collect()
}

#[test]
fn table_values_and_refresh() {
    let t = Timing::named("cta:97", "t").unwrap();
    assert_eq!((t.hactive, t.vactive, t.htotal, t.vtotal, t.pixel_clock_khz), (3840, 2160, 4400, 2250, 594_000));
    assert!((t.refresh_hz() - 60.0).abs() < 1e-9);
    assert!((Timing::named("cta:95", "t").unwrap().refresh_hz() - 30.0).abs() < 1e-9);
    assert!((Timing::named("dmt:0x52", "t").unwrap().refresh_hz() - 60.0).abs() < 1e-9);
    for t in all_timings() {
        t.check("t").unwrap();
        let hz = t.refresh_hz();
        assert!((23.9..=60.4).contains(&hz), "{} {hz}", t.name);
    }
    assert!(Timing::named("cta:99", "t").unwrap_err().message.contains("known"));
    assert!(Timing::named("vga:1", "t").is_err());
}

#[test]
fn firmware_relations_on_the_rows_match_the_requested_refresh() {
    let link = DpLink { rate: DpRate::Hbr2, lanes: 4 };
    let mut served = 0;
    for t in all_timings() {
        let rows = dp_rows(&SignalState::new(t.clone()), &link).unwrap();
        let at = |a: u32| rows.iter().find(|r| r.address == a).map(|r| u32::from(r.value)).unwrap();
        let mvid = at(0xA02C_3CC0) | at(0xA02C_3CC1) << 8 | at(0xA02C_3CC4) << 16;
        let nvid = at(0xA02C_3CC8) | at(0xA02C_3CC9) << 8 | at(0xA02C_3CCC) << 16;
        let clock = firmware_pixel_clock_10khz(link.rate.code(), mvid, nvid);
        let hz = firmware_refresh_hz(clock, t.htotal, t.vtotal);
        assert!((hz - t.refresh_hz()).abs() <= 0.3, "{}: firmware {hz} Hz, timing {} Hz", t.name, t.refresh_hz());
        served += 1;
    }
    assert!(served >= 14);
}

#[test]
fn rows_follow_lanes_and_refuse_what_a_link_cannot_carry() {
    let uhd = SignalState::new(Timing::named("cta:97", "t").unwrap());
    let rows = dp_rows(&uhd, &DpLink { rate: DpRate::Hbr2, lanes: 4 }).unwrap();
    assert_eq!(rows.len(), 11 + 11 * 2);
    let lock = |r: &[emu_source::Row]| {
        r.iter().filter(|x| x.address == 0xA02C_185C || x.address == 0xA02C_185D).map(|x| x.value).collect::<Vec<_>>()
    };
    assert_eq!(lock(&rows), [0x77, 0x77]);
    let fhd = SignalState::new(Timing::named("cta:16", "t").unwrap());
    assert_eq!(lock(&dp_rows(&fhd, &DpLink { rate: DpRate::Hbr, lanes: 2 }).unwrap()), [0x77, 0x00]);
    let vga = SignalState::new(Timing::named("cta:1", "t").unwrap());
    assert_eq!(lock(&dp_rows(&vga, &DpLink { rate: DpRate::Hbr, lanes: 1 }).unwrap()), [0x07, 0x00]);
    let e = dp_rows(&uhd, &DpLink { rate: DpRate::Hbr, lanes: 2 }).unwrap_err();
    assert!(e.message.contains("Gbit/s"), "{e}");
    let mut deep = uhd.clone();
    deep.depth = 12;
    assert!(dp_rows(&deep, &DpLink { rate: DpRate::Hbr2, lanes: 4 }).is_err(), "36 bit 4K60 needs more than HBR2 x4");
}

#[test]
fn a_420_source_sends_the_vsc_format_and_a_half_width_capture() {
    let link = DpLink { rate: DpRate::Hbr2, lanes: 4 };
    let mut uhd = SignalState::new(Timing::named("cta:97", "t").unwrap());
    let rgb = dp_rows(&uhd, &link).unwrap();
    uhd.format = emu_source::Format::Ycbcr420;
    let rows = dp_rows(&uhd, &link).unwrap();
    let at = |r: &[emu_source::Row], a: u32| r.iter().find(|x| x.address == a).map(|x| x.value);
    let width = |r: &[emu_source::Row]| u16::from_le_bytes([at(r, 0xA026_0854).unwrap(), at(r, 0xA026_0855).unwrap()]);
    assert_eq!((width(&rgb), width(&rows)), (959, 479));
    assert_eq!(rows.len(), rgb.len() + 5);
    assert_eq!(
        (at(&rows, 0xA02C_3CB9), at(&rows, 0xA02C_5060), at(&rows, 0xA02C_5061)),
        (Some(0x40), Some(0x30), Some(0x81))
    );
    assert!(at(&rgb, 0xA02C_3CB9).is_none(), "other formats serve the rows they served before");
}

#[test]
fn edid_presets_are_synthetic_with_valid_checksums() {
    for name in preset_names() {
        let spec = preset(name).unwrap();
        let edid = build_edid(&spec).unwrap();
        assert!(block_checksum_ok(&edid), "{name}: {}", summarize(&edid));
        assert_eq!(&edid[..8], &[0, 255, 255, 255, 255, 255, 255, 0]);
        assert_eq!(&edid[12..16], &[0, 0, 0, 0], "serial is 0");
        assert_eq!(&edid[8..10], &[0x4F, 0x2E], "made-up manufacturer id SYN");
        assert_eq!(edid.len(), 128 * (1 + usize::from(edid[126])));
        assert!(edid.windows(9).any(|w| w == b"SYNTHETIC"));
        // the preferred timing round-trips through the detailed timing descriptor
        let t = &spec.timings[0];
        let d = &edid[54..72];
        assert_eq!(u32::from(d[0]) | u32::from(d[1]) << 8, t.pixel_clock_khz / 10);
        assert_eq!(u32::from(d[2]) | u32::from(d[4] >> 4) << 8, t.hactive);
        assert_eq!(u32::from(d[5]) | u32::from(d[7] >> 4) << 8, t.vactive);
        assert_eq!(u32::from(d[3]) | u32::from(d[4] & 15) << 8, t.htotal - t.hactive);
    }
    let mut broken = build_edid(&preset("synthetic_uhd60").unwrap()).unwrap();
    broken[100] ^= 1;
    assert!(!block_checksum_ok(&broken) && summarize(&broken).contains("bad"));
    assert!(!preset_names().is_empty() && preset("nope").is_none());
    let hdr = build_edid(&preset("synthetic_uhd60_hdr").unwrap()).unwrap();
    assert_eq!(hdr.len(), 256);
    assert!(hdr[128..].windows(2).any(|w| w == [7 << 5 | 3, 0x06]), "HDR static metadata block");
    let none = EdidSpec { timings: vec![], ..preset("synthetic_fhd").unwrap() };
    assert!(build_edid(&none).is_err());
}

#[test]
fn embedded_maps_parse_and_are_listed() {
    assert_eq!(embedded_map_ids(), ["dell-up2718q", "ktc-m27p20p", "cooler-master-gp27u"]);
    for id in embedded_map_ids() {
        let m = embedded_map(id).unwrap().unwrap();
        assert_eq!(m.board, id);
        assert!(!m.ports.is_empty());
    }
    assert!(embedded_map("dough-spectrum-one").unwrap().is_none());
    let dell = embedded_map("dell-up2718q").unwrap().unwrap();
    assert_eq!(dell.ports["dp1"].status.word(), "located");
    assert_eq!(dell.ports["hdmi1"].status.word(), "located");
    for id in ["ktc-m27p20p", "cooler-master-gp27u"] {
        let m = embedded_map(id).unwrap().unwrap();
        let word = |p: &str| m.ports[p].status.word();
        assert_eq!(
            [word("dp1"), word("dp2"), word("hdmi1"), word("hdmi2")],
            ["located", "located", "located", "located"]
        );
    }
}

#[test]
fn map_schema_is_strict() {
    let text = embedded_text();
    let e = SourceMap::parse(&text.replace("\"rx\": 1,", "\"rx\": 1, \"hdcp\": 1,")).unwrap_err();
    assert!(e.message.contains("unknown key"), "{e}");
    assert!(SourceMap::parse(&text.replace("emu.source-map/1", "emu.source-map/2")).is_err());
    assert!(SourceMap::parse(&text.replace("\"fixed_timing\": \"cta:97\"", "\"fixed_timing\": \"cta:98\"")).is_err());
    let _ = Clock::Ticks;
    let _ = SourceFile::parse;
}

fn embedded_text() -> String {
    include_str!("../../../data/boards/dell-up2718q.source.json").to_owned()
}
