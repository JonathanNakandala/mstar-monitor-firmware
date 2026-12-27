//! The input events each embedded board defines, as data (no firmware): the names, the button-byte values and
//! that the cited code is the key scan. The runs that show what the firmware does with them are `events_input.rs` and
//! `events_input_siblings.rs` (ignored tier).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{Effect, KeyOp, embedded};

fn key_value(board: &str, event: &str) -> (KeyOp, u32) {
    let b = embedded(board).unwrap();
    match b.events.events[event].effects[0].effect {
        Effect::Key { op, value } => (op, value),
        ref other => panic!("{event} is not a key effect: {other:?}"),
    }
}

#[test]
fn the_dell_keys_are_the_scan_bits_and_cite_the_scan() {
    for (event, value) in [
        ("key_press_power", 0x01),
        ("key_press_exit", 0x02),
        ("key_press_button2", 0x04),
        ("key_press_button3", 0x08),
        ("key_press_menu", 0x10),
        ("key_press_button1", 0x20),
    ] {
        assert_eq!(key_value("dell-up2718q", event), (KeyOp::Or, value), "{event}");
        let reads = &embedded("dell-up2718q").unwrap().events.events[event].effects[0].reads;
        assert!(reads.contains("0x2666ef") && reads.contains("0x266732"), "{event}: {reads}");
    }
    assert_eq!(key_value("dell-up2718q", "key_release_all"), (KeyOp::Set, 0));
}

#[test]
fn the_dell_cable_and_lock_events_hold_and_release_the_bytes_the_firmware_reads() {
    let b = embedded("dell-up2718q").unwrap();
    let writes = |name: &str| -> Vec<(u32, u32)> {
        b.events.events[name]
            .effects
            .iter()
            .map(|c| match c.effect {
                Effect::Write { address, value, .. } => (address, value),
                Effect::Release { address, .. } => (address, u32::MAX),
                ref other => panic!("{other:?}"),
            })
            .collect()
    };
    assert_eq!(writes("cable_unplug_dp1"), [(0xA000_0870, 0x20), (0xA000_094C, 1)]);
    assert_eq!(writes("cable_plug_dp1"), [(0xA000_0870, u32::MAX), (0xA000_094C, u32::MAX)]);
    assert_eq!(writes("lane_lock_lost_dp1"), [(0xA02C_185C, 0)]);
    assert_eq!(writes("lane_lock_regained_dp1"), [(0xA02C_185C, u32::MAX)]);
    for name in ["cable_unplug_dp1", "lane_lock_lost_dp1"] {
        assert!(b.events.events[name].effects.iter().all(|c| c.reads.contains("0x2174") || c.reads.contains("0x2168")));
    }
}

#[test]
fn the_siblings_define_the_raw_button_bytes_and_the_lut_port_device() {
    for id in ["ktc-m27p20p", "cooler-master-gp27u"] {
        assert_eq!(key_value(id, "key_press_power"), (KeyOp::Or, 1), "{id}");
        for (name, v) in [("raw_04", 4), ("raw_08", 8), ("raw_10", 0x10), ("raw_20", 0x20), ("raw_40", 0x40)] {
            assert_eq!(key_value(id, &format!("key_press_{name}")), (KeyOp::Or, v), "{id} {name}");
        }
        assert_eq!(key_value(id, "key_release_all"), (KeyOp::Set, 0), "{id}");
        let b = embedded(id).unwrap();
        let d = b.devices.iter().find(|d| d.id == "lut-port-start").expect("the LUT port start-bit device");
        assert_eq!(
            (d.kind.as_str(), d.model.as_str()),
            ("boot-stub", "self-clear:0xa0205ff9,0xa02057f9,0xa02057e9,0xa0205fe9:0x80")
        );
    }
    assert_eq!(key_value("ktc-m27p20p", "key_press_exit"), (KeyOp::Or, 2));
    assert_eq!(key_value("cooler-master-gp27u", "key_press_raw_02"), (KeyOp::Or, 2));
}

/// Without it the UP3218K's colour table loaders wait 100 ms per entry and a preset change never ends
/// (`data/scenarios/up3218k_preset_modes.jsonl` is the run on the real images).
#[test]
fn both_up3218k_images_clear_the_colour_table_strobe_of_both_banks() {
    for id in ["dell-up3218k", "dell-up3218k-m2t102"] {
        let b = embedded(id).unwrap();
        let d = b.devices.iter().find(|d| d.id == "freeze1-colour-table-strobe").expect("the colour table strobe");
        assert_eq!(
            (d.kind.as_str(), d.model.as_str(), d.present),
            ("boot-stub", "self-clear:0xa0205fc0,0xa02057c0:0x08", Some(true))
        );
    }
}

#[test]
fn boards_without_a_key_route_define_no_events() {
    for id in ["hp-u28", "lg-27gl850"] {
        assert!(embedded(id).unwrap().events.events.is_empty(), "{id}");
    }
}
