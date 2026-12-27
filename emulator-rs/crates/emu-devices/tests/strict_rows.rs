//! The registers that stopped or flagged strict runs of the former problem rows are owned (listed) by the row, as
//! tagged latches of the spec (overlays 002 and 005). Static: no boot; the strict firmware runs are in the task report and in
//! `emu-machine` (`hdmi_scenarios`). Row, receiver and the first byte of each register the strict run touched.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use emu_devices::scenario::{Options, Scenario, Spec};
use std::collections::BTreeSet;

/// Bytes of a 16-bit register at `first`.
fn word(first: u32) -> [u32; 2] {
    [first, first + 1]
}

fn owned(row: &str, rx: u32) -> BTreeSet<u32> {
    let options = Options { rx, ..Options::default() };
    Scenario::from_embedded(&[row], &options).unwrap().plan().owned().into_iter().collect()
}

#[test]
fn the_unlisted_bytes_of_the_former_strict_stops_are_owned() {
    // (row, rx, bytes). 4K60 4:4:4 rate tracking, FreeSync frame sync, receiver 2 event status.
    // The window routing block of the 4:2:0 row and the boot bytes of the DisplayPort rows.
    let mut cases: Vec<(&str, u32, Vec<u32>)> = vec![
        (
            "hdmi_4k60_ycbcr444",
            0,
            [0xA02E_0610, 0xA02E_2060].iter().flat_map(|a| word(*a)).chain([0xA02E_218C]).collect(),
        ),
        ("hdmi_freesync", 0, vec![0xA026_1424, 0xA026_1470, 0xA026_1471]),
        ("hdmi_1080p60_rgb", 1, vec![0xA02E_73C5]),
        ("dp_freesync", 0, vec![0xA026_0824, 0xA026_0870, 0xA026_0871]),
    ];
    let routing: Vec<u32> = [0xA020_5C0C, 0xA026_280C, 0xA026_2810, 0xA026_2820, 0xA026_2828, 0xA026_282C, 0xA026_283C]
        .iter()
        .flat_map(|a| word(*a))
        .collect();
    for rx in [0, 1] {
        cases.push(("hdmi_4k60_ycbcr420", rx, routing.clone()));
    }
    let boot: Vec<u32> =
        vec![0xA020_501C, 0xA020_5E09, 0xA020_5E15, 0xA020_5E21, 0xA020_5E2D, 0xA020_7509, 0xA022_4018, 0xA022_4019];
    for row in ["dp_freesync", "dp_hdr10"] {
        cases.push((row, 0, boot.clone()));
    }
    for (row, rx, bytes) in cases {
        let own = owned(row, rx);
        let missing: Vec<String> = bytes.iter().filter(|a| !own.contains(a)).map(|a| format!("{a:#010x}")).collect();
        assert!(missing.is_empty(), "{row} rx{rx} does not own {missing:?}");
    }
}

#[test]
fn the_window_routing_registers_of_the_spec_are_tagged_latches_with_evidence() {
    let spec = Spec::embedded().unwrap();
    let ids: Vec<&str> =
        spec.registers.iter().map(|r| r.id.as_str()).filter(|i| i.contains(".win_") || i.contains(".boot_")).collect();
    assert_eq!(ids.len(), 14, "{ids:?}");
    for id in ids {
        let reg = spec.register(id).unwrap();
        assert!(matches!(reg.role.as_str(), "latch"), "{id}: role {}", reg.role);
        assert!(matches!(reg.tag, emu_devices::inputsignal::Tag::C | emu_devices::inputsignal::Tag::I), "{id}");
    }
}
