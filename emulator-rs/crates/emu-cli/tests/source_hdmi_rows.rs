//! Eight of the twelve scenario rows of `emu-devices` expressed as source states; the receiver rows the source
//! lowering generates are compared with the bytes the scenario plan serves (all pinned; the differences are named).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_devices::scenario::{Options, Scenario};
use emu_source::{Audio, AudioKind, Colorimetry, Format, Hdr, Range, SignalState, Timing, Vrr, VrrKind, hdmi_rows};
use std::collections::BTreeMap;

fn state(timing: &str, f: impl FnOnce(&mut SignalState)) -> SignalState {
    let mut s = SignalState::new(Timing::named(timing, "t").unwrap());
    s.range = Range::Default;
    f(&mut s);
    s
}

/// The scenario rows that are a signal state, with the state.
fn mapped() -> Vec<(&'static str, SignalState)> {
    let audio = |kind| Audio { kind, channels: 2, rate_khz: 48 };
    vec![
        ("hdmi_1080p60_rgb", state("cta:16", |_| {})),
        ("hdmi_4k60_ycbcr444", state("cta:97", |s| s.format = Format::Ycbcr444)),
        ("hdmi_4k60_ycbcr420", state("cta:97", |s| s.format = Format::Ycbcr420)),
        ("hdmi_4k30_rgb", state("cta:95", |_| {})),
        (
            "hdmi_hdr10_infoframe",
            state("cta:16", |s| {
                s.hdr = Hdr::Hdr10;
                s.colorimetry = Colorimetry::Bt2020;
            }),
        ),
        ("hdmi_freesync", state("cta:16", |s| s.vrr = Vrr { kind: VrrKind::Freesync, min_hz: 0.0, max_hz: 0.0 })),
        ("hdmi_audio_lpcm", state("cta:16", |s| s.audio = audio(AudioKind::Lpcm))),
        ("hdmi_audio_nonpcm", state("cta:16", |s| s.audio = audio(AudioKind::Nonpcm))),
    ]
}

/// Differences between the lowering and the scenario plan of `id` on receiver `rx`.
fn diff(id: &str, s: &SignalState, rx: u32) -> Vec<String> {
    let scenario = Scenario::from_embedded(&[id], &Options { rx, ..Options::default() }).unwrap();
    let plan = scenario.plan();
    let served: BTreeMap<u32, u8> = plan.initial.bytes.iter().map(|(a, v, _)| (*a, *v)).collect();
    let own: BTreeMap<u32, u8> =
        plan.initial.bytes.iter().filter(|b| !plan.origins[b.2].register.contains('(')).map(|b| (b.0, b.1)).collect();
    let rows = hdmi_rows(s, rx as u8).unwrap();
    let mut out = Vec::new();
    // The capture h period is computed from the timing now (the scenario plan keeps the constant 0x8200 = 64 counts of
    // a 12 MHz reference); the two bytes are compared in `the_capture_h_period_is_computed_from_the_timing`.
    let h_period = if rx == 0 { 0xa026_1480u32 } else { 0xa026_1880 };
    for r in rows.rows.iter().filter(|r| r.address & !1 != h_period) {
        match served.get(&r.address) {
            Some(v) if *v == r.value => {}
            Some(v) => out.push(format!("{:#x}: lowering {:#04x}, scenario {v:#04x}", r.address, r.value)),
            None if r.value == 0 => {}
            None => out.push(format!("{:#x}: lowering {:#04x}, scenario serves nothing", r.address, r.value)),
        }
    }
    let mine: BTreeMap<u32, u8> = rows.rows.iter().map(|r| (r.address, r.value)).collect();
    let own: BTreeMap<u32, u8> = own.into_iter().filter(|(a, _)| a & !1 != h_period).collect();
    for (a, v) in &own {
        if !mine.contains_key(a) && *v != 0 {
            out.push(format!("{a:#x}: scenario {v:#04x}, lowering serves nothing"));
        }
    }
    let mut want: Vec<(u32, u32)> = plan.initial.arms.iter().map(|a| (a.addr, a.bits)).collect();
    let mut got = rows.arms.clone();
    want.sort_unstable();
    got.sort_unstable();
    if want != got {
        out.push(format!("arms: lowering {got:x?}, scenario {want:x?}"));
    }
    out
}

/// The only differences, named: the scenario row marks 24 bit colour explicitly (`CD 4`) where a state with 8 bit says "not
/// indicated" (CD 0, the value models), and its 4:2:0 AVI leaves colorimetry unsignalled where the state says BT.709.
fn expected(id: &str, rx: u32) -> Vec<String> {
    let gcp = if rx == 0 { 0xa02e_6055u32 } else { 0xa02e_6455 };
    let avi_pb2 = if rx == 0 { 0xa02e_6101u32 } else { 0xa02e_6501 };
    match id {
        "hdmi_4k60_ycbcr444" => vec![format!("{gcp:#x}: lowering 0x00, scenario 0x04")],
        "hdmi_4k60_ycbcr420" => vec![format!("{avi_pb2:#x}: lowering 0x80, scenario 0x00")],
        _ => Vec::new(),
    }
}

#[test]
fn eight_scenario_rows_are_source_states_and_lower_to_the_same_bytes() {
    for rx in [0, 1] {
        for (id, s) in mapped() {
            let mut got = diff(id, &s, rx);
            if id == "hdmi_hdr10_infoframe" {
                // The scenario plan puts PB1 at window byte 0 (0xa02e6380); the firmware reads the window pair-swapped, so
                // the lowering puts the whole frame in the firmware's order and the DRM window is the one named difference.
                let base = if rx == 0 { "0xa02e63" } else { "0xa02e67" };
                let (drm, rest): (Vec<_>, Vec<_>) = got.into_iter().partition(|d| d.starts_with(base));
                assert!(drm.len() >= 26, "rx{rx}: the DRM window rows differ from the scenario plan: {drm:?}");
                got = rest;
            }
            assert_eq!(got, expected(id, rx), "rx{rx} {id}");
        }
    }
}

#[test]
fn the_drm_window_follows_the_firmware_byte_order() {
    // Window byte k is buffer byte k ^ 1 of [version, length, checksum, PB1..PB26]; the EOTF is window byte 2.
    for (rx, base) in [(0u8, 0xa02e_6380u32), (1, 0xa02e_6780)] {
        for (hdr, eotf) in [(Hdr::Hdr10, 2u8), (Hdr::Hlg, 3)] {
            let s = state("cta:16", |s| s.hdr = hdr);
            let rows = hdmi_rows(&s, rx).unwrap().rows;
            let at = |a: u32| rows.iter().find(|r| r.address == a).map(|r| r.value).unwrap();
            assert_eq!(at(base + 4), eotf, "rx{rx}: EOTF at window byte 2");
            assert_eq!((at(base), at(base + 1)), (26, 1), "length then version");
            let frame = emu_source::drm_frame(hdr).unwrap();
            assert_eq!(at(base + 5), frame.checksum());
            assert_eq!(
                rows.iter().filter(|r| (base..base + 0x40).contains(&r.address)).count(),
                29,
                "3 header bytes and PB1..PB26"
            );
        }
        let sdr = hdmi_rows(&state("cta:16", |_| {}), rx).unwrap().rows;
        assert!(sdr.iter().all(|r| !(base..base + 0x40).contains(&r.address)), "no DRM rows without HDR");
    }
}

#[test]
fn the_other_four_rows_are_not_signal_states() {
    // Named so a new row is noticed: these are timelines, a monitor-side input selection and DisplayPort packet pages.
    let mapped_ids: Vec<&str> = mapped().iter().map(|m| m.0).collect();
    let all = Scenario::from_embedded(&["hdmi_1080p60_rgb"], &Options::default()).unwrap();
    assert!(all.plan().rows.contains(&"hdmi_1080p60_rgb".to_owned()));
    let rest = ["hdmi_unplug_replug", "source_switch_dp_to_hdmi", "dp_hdr10", "dp_freesync"];
    for id in rest {
        assert!(!mapped_ids.contains(&id) && Scenario::from_embedded(&[id], &Options::default()).is_ok(), "{id}");
    }
    assert_eq!(mapped_ids.len() + rest.len(), 12);
}

#[test]
fn the_capture_h_period_is_computed_from_the_timing() {
    for (rx, base) in [(0u8, 0xa026_1480u32), (1, 0xa026_1880)] {
        for (id, s) in mapped() {
            let rows = hdmi_rows(&s, rx).unwrap().rows;
            let at = |a: u32| rows.iter().find(|r| r.address == a).map(|r| r.value).unwrap();
            let got = u16::from(at(base)) | u16::from(at(base + 1)) << 8;
            let want = emu_source::h_period(s.timing.htotal, s.timing.pixel_clock_khz);
            assert_eq!(got, want, "rx{rx} {id}");
            assert!(got & 0x8000 != 0 && (got & 0x3fff) >= 80, "{id}: fine-unit flag and a valid period");
        }
    }
}
