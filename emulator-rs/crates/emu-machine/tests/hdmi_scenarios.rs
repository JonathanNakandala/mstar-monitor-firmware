//! HDMI and input scenarios against the firmware. Each row is attached to a machine restored from a boot
//! snapshot and run for some ticks; the tests report which firmware state it reaches and which registers are unlisted
//! (strict mode: the first one stops the run; learn mode: all of them). The rows are `proposed`: derived, not measured.
//!
//! `#[ignore]`d (each boots 68 million instructions; run in release):
//! `cargo test --release -p emu-machine --test hdmi_scenarios -- --ignored --nocapture`
//! Set `HDMI_SCENARIO_OUT=<file>` to also write the observations as text (used for the gap list).
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    dead_code,
    clippy::many_single_char_names,
    clippy::too_many_lines,
    clippy::default_trait_access,
    clippy::semicolon_if_nothing_returned
)]

mod common;
mod hdmi_support;

use common::{patched_image, stock_image};
use emu_devices::scenario::Options;
use emu_testkit::skip_unless;
use hdmi_support::{Boot, Input, Obs, SOURCE_AT, boot, describe, run};
use std::collections::BTreeSet;

/// What each row must show, measured.
/// The HDMI rows do NOT reach input state 4; these assertions pin the measured behaviour so a model change that moves it
/// (either way) is noticed.
fn check_row(label: &str, learn: bool, o: &Obs) {
    let port = o.window_port & 0xFF;
    match *label.split(' ').collect::<Vec<_>>().as_slice() {
        ["A", "dp_hdr10"] if !learn => {
            assert_eq!(o.record_state[1], 4, "the DP row still classifies with the paged window attached");
            assert!(o.served_log.contains("0xa02c5038 dp.sdp_absent"), "the firmware reads the packet-absent byte");
            assert!(o.served_log.contains("0xa02c5040 dp.sdp_data"), "and the packet bytes");
        }
        ["A", "DP", ..] => assert_eq!((port, o.record_state[1]), (1, 4)),
        ["B", "no", ..] | ["B", "hdmi_1080p60_rgb"] if learn => {
            assert!(o.stopped.is_none(), "{label}: {:?}", o.stopped)
        }
        _ => {}
    }
}

#[test]
#[ignore = "boots 68 million instructions three times; run in release"]
fn every_row_against_the_firmware() {
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let a = boot(&image, None);
    let with_source = |v: u8| {
        let mut e = a.eeprom.clone();
        e[SOURCE_AT] = v;
        boot(&image, Some(&e))
    };
    let (b, c) = (with_source(1), with_source(2));
    let mut out = format!(
        "EEPROM source byte 0x0c58 of the default boot = {}; boots A (default), B (1), C (2)\n",
        a.eeprom[SOURCE_AT]
    );
    let o = Options::default();
    let rx1 = Options { rx: 1, ..Options::default() };
    let rearm = Options { rearm_ticks: Some(50), ..Options::default() };
    let rows = |ids: &'static [&'static str], o: &Options| Input::Rows(ids, o.clone());
    let cases: Vec<(&str, &Boot, Input, u32)> = vec![
        ("A no signal", &a, Input::None, 6000),
        ("A DP 4K60 overlay", &a, Input::Dp4k60, 6000),
        ("B no signal", &b, Input::None, 6000),
        ("C no signal", &c, Input::None, 6000),
        ("B hdmi_1080p60_rgb", &b, rows(&["hdmi_1080p60_rgb"], &o), 6000),
        ("B hdmi_1080p60_rgb rearm50", &b, rows(&["hdmi_1080p60_rgb"], &rearm), 6000),
        ("B hdmi_4k60_ycbcr444", &b, rows(&["hdmi_4k60_ycbcr444"], &o), 6000),
        ("B hdmi_4k60_ycbcr420", &b, rows(&["hdmi_4k60_ycbcr420"], &o), 6000),
        ("B hdmi_4k30_rgb", &b, rows(&["hdmi_4k30_rgb"], &o), 6000),
        ("B hdmi_hdr10_infoframe", &b, rows(&["hdmi_hdr10_infoframe"], &o), 6000),
        ("B hdmi_freesync", &b, rows(&["hdmi_freesync"], &o), 6000),
        ("B hdmi_unplug_replug", &b, rows(&["hdmi_unplug_replug"], &o), 12000),
        ("C hdmi_1080p60_rgb rx1", &c, rows(&["hdmi_1080p60_rgb"], &rx1), 6000),
        ("A source_switch_dp_to_hdmi", &a, rows(&["source_switch_dp_to_hdmi"], &o), 9000),
        ("A dp_hdr10", &a, rows(&["dp_hdr10"], &o), 6000),
        ("A dp_freesync", &a, rows(&["dp_freesync"], &o), 6000),
    ];
    let mut base: std::collections::BTreeMap<String, BTreeSet<(u32, bool, bool)>> = Default::default();
    for (label, boot, input, ticks) in &cases {
        for learn in [false, true] {
            let name = format!("{label} [{}]", if learn { "learn" } else { "strict" });
            let mut o = run(&image, boot, learn, input, &name, *ticks);
            let key = format!("{}{}", &label[..1], learn);
            if label.contains("no signal") || label.contains("DP 4K60") {
                base.insert(key.clone(), o.unlisted.clone());
            }
            let baseline = base.get(&key).cloned().unwrap_or_default();
            o.unlisted = o.unlisted.difference(&baseline).copied().collect();
            let text = describe(&o);
            eprintln!("{text}");
            out.push_str(&text);
            check_row(label, learn, &o);
            if !learn {
                out.push_str(&o.served_log);
            }
        }
    }
    if let Ok(path) = std::env::var("HDMI_SCENARIO_OUT") {
        std::fs::write(path, out).unwrap();
    }
}
