//! What the two UP3218K profiles gained beyond: the DDC maps in `data/ddc/`, the PM read hook and the key
//! events. Default tier: the files parse and carry the addresses, the profiles name the events with the Dell key
//! bits. Ignored tier (needs the git-ignored firmware library; skips when an image is absent): the DDC examples answer
//! and the fifth hangs at the unclocked bank as on the Dell, and a plug plus two menu taps walks the UI state byte
//! 9, 0x0f, 0x10 on both images. Emulator only. Grades: addresses [I] (structural match), the runs [C].
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::events::Schedule;
use emu_machine::{DdcHost, DdcMap, Machine, RunEnd, Session, embedded};
use emu_testkit::repo_file;
use serde_json::json;
use std::fmt::Write;

struct Image {
    board: &'static str,
    file: &'static str,
    /// DDC map: main loop, buffers, lengths, states, parser, checksummed, register read.
    ddc: [u32; 7],
    ui_state: u32,
    key_scan: &'static str,
    /// Reply to get VCP 0x10 (length byte, 0x02, 0x00, 0x10, 0x00, max high/low, current high/low, checksum).
    vcp: &'static str,
}

const IMAGES: [Image; 2] = [
    Image {
        board: "dell-up3218k",
        file: "dell-up3218k_M2T204_update-image_dc25f35062a5.bin",
        ddc: [0x25_b194, 0x37_96a2, 0x36_b346, 0x36_b354, 0x26_79c6, 0x20_f455, 0x23_a84e],
        ui_state: 0x36_e804,
        key_scan: "0x25c771",
        vcp: "88020010000064004b8b",
    },
    Image {
        board: "dell-up3218k-m2t102",
        file: "dell-up3218k_M2T102_update-image_5b6a81d04eb8.bin",
        ddc: [0x25_b12d, 0x37_8fda, 0x36_ac96, 0x36_aca4, 0x26_7887, 0x20_f455, 0x23_a7df],
        ui_state: 0x36_e150,
        key_scan: "0x25c70a",
        vcp: "880200100000ff00c09b",
    },
];
const KEYS: [(&str, u64); 6] = [
    ("key_press_button1", 0x20),
    ("key_press_menu", 0x10),
    ("key_press_button3", 8),
    ("key_press_button2", 4),
    ("key_press_exit", 2),
    ("key_press_power", 1),
];

fn ddc_map(i: &Image) -> DdcMap {
    let path = repo_file(&format!("emulator-rs/data/ddc/{}.json", i.board)).unwrap();
    DdcMap::from_json(&std::fs::read_to_string(path).unwrap()).unwrap()
}

#[test]
fn the_ddc_maps_carry_the_upg6_addresses() {
    for i in &IMAGES {
        let m = ddc_map(i);
        let got =
            [m.main_loop, m.buffers, m.lengths, m.states, m.parser, m.checksummed.unwrap(), m.register_read.unwrap()];
        assert_eq!(got, i.ddc, "{}", i.board);
        assert_eq!((m.buffer_size, m.complete), (64, 5), "{}", i.board);
    }
}

#[test]
fn the_profiles_name_the_dell_events_with_the_dell_key_bits_and_the_pm_hooks() {
    for i in &IMAGES {
        let b = embedded(i.board).unwrap();
        assert_eq!((b.hooks.pm_read, b.hooks.pm_key_xdata), (Some(0x20_fecb), Some(0x5f80)), "{}", i.board);
        let names = b.events.names();
        for n in ["source_plug_dp1", "source_unplug_dp1", "key_release_all"] {
            assert!(names.contains(&n), "{}: {n}", i.board);
        }
        for (n, _) in KEYS {
            assert!(names.contains(&n), "{}: {n}", i.board);
        }
        // Not inherited and not invented: no HPD, cable or lane-lock events (not established).
        assert_eq!(names.len(), 9, "{}: {names:?}", i.board);
        let text =
            std::fs::read_to_string(repo_file(&format!("emulator-rs/data/boards/{}.json", i.board)).unwrap()).unwrap();
        assert!(text.contains(i.key_scan), "{}: key scan cited", i.board);
    }
}

fn booted(i: &Image) -> Option<Machine> {
    let Some(path) = repo_file(&format!("firmware-library/extracted/up3218k/{}", i.file)) else {
        eprintln!("skip: no image {}", i.file);
        return None;
    };
    let mut m = Machine::from_board(&emu_core::dump::read(path).unwrap(), embedded(i.board).unwrap()).unwrap();
    m.run_until(&[ddc_map(i).main_loop], 400_000_000).unwrap();
    Some(m)
}

#[test]
#[ignore = "boots 126M instructions per image, needs the local firmware library"]
fn the_ddc_examples_answer_and_the_fifth_hangs_at_the_unclocked_bank() {
    for i in &IMAGES {
        let Some(mut m) = booted(i) else { continue };
        let snap = m.snapshot();
        let hex = |r: &emu_machine::DdcReply| {
            r.reply.iter().fold(String::new(), |mut s, b| {
                let _ = write!(s, "{b:02x}");
                s
            })
        };
        let mut host = DdcHost::with_map(&mut m, &[], ddc_map(i));
        let vcp = host.get_vcp(0x10, 0).unwrap();
        assert_eq!((hex(&vcp).as_str(), vcp.ended.as_str()), (i.vcp, "replied"), "{}", i.board);
        m.restore(&snap).unwrap();
        let cc = DdcHost::with_map(&mut m, &[], ddc_map(i)).send(&[0xcc, 0x3a], 0, 2).unwrap();
        assert_eq!(hex(&cc), "86312e312e310089", "{}: CC 3A", i.board);
        for (handle, want) in [(0x2e80_0048, "8100bf"), (0x0000_042e, "8104bb")] {
            m.restore(&snap).unwrap();
            let r = DdcHost::with_map(&mut m, &[], ddc_map(i)).read_register(handle, 0).unwrap();
            assert_eq!(hex(&r), want, "{}: register {handle:#x}", i.board);
        }
        m.restore(&snap).unwrap();
        let r = DdcHost::with_map(&mut m, &[], ddc_map(i)).read_register(0x2e90_2f48, 0).unwrap();
        assert_eq!((r.ended.as_str(), r.hung_at), ("hang", Some(0xa040_bc90)), "{}: Dell parity", i.board);
    }
}

#[test]
#[ignore = "boots 126M instructions per image and runs 17,000 ticks, needs the local firmware library"]
fn a_plug_and_two_menu_taps_walk_the_ui_state_byte_on_both_images() {
    for i in &IMAGES {
        let Some(mut m) = booted(i) else { continue };
        let entries = [
            (0, "source_plug_dp1"),
            (9_000, "key_press_menu"),
            (9_300, "key_release_all"),
            (12_400, "key_press_menu"),
            (12_700, "key_release_all"),
        ];
        let list: Vec<_> = entries.iter().map(|(t, e)| json!({"at": {"ticks": t}, "event": e})).collect();
        let text = json!({"schema": "emu.events/1", "events": list}).to_string();
        m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
        let mut s = Session::attach(&mut m, false).unwrap();
        let mut seen = Vec::new();
        for _ in 0..17_000 / 50 {
            assert_eq!(s.run(&mut m, 50).unwrap(), RunEnd::Time, "{}", i.board);
            seen.push(m.read_memory(i.ui_state, 1).unwrap()[0]);
        }
        seen.dedup();
        assert_eq!(seen.last(), Some(&0x10), "{}: {seen:x?}", i.board);
        assert!(seen.contains(&9) && seen.contains(&0x0f), "{}: {seen:x?}", i.board);
    }
}
