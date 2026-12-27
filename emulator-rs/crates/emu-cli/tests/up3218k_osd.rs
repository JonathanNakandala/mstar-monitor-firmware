//! The OSD maps of the two UP3218K images (`emulator-rs/data/osd/`, passed with `--osd-map`). Default tier: the
//! maps parse with the addresses earlier work found. Ignored tier (needs the git-ignored firmware library): the same key walk
//! on both images gives the same UI state sequence and the same draw types and rectangles; only window ids (two lower
//! on M2T102: the M2T204 build has two more windows) and pointer-valued records differ. Emulator only, [I] maps, [C] run.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, scratch, stdout};
use emu_osd::OsdMap;
use emu_testkit::repo_file;
use serde_json::Value;

/// Board, image file, draw pc, show pc, move pc, UI state byte, focus word.
const IMAGES: [(&str, &str, u32, u32, u32, u32, u32); 2] = [
    (
        "dell-up3218k",
        "dell-up3218k_M2T204_update-image_dc25f35062a5.bin",
        0x27_d7e8,
        0x28_0577,
        0x28_00f6,
        0x36_e804,
        0x36_889c,
    ),
    (
        "dell-up3218k-m2t102",
        "dell-up3218k_M2T102_update-image_5b6a81d04eb8.bin",
        0x27_cbf9,
        0x27_f988,
        0x27_f507,
        0x36_e150,
        0x36_81ec,
    ),
];
const WALK: &str = "plug\nwait 9000\nmark settled\ntap ok\ntap ok\ntap down\ntap up\ntap back\n";

fn map(board: &str) -> OsdMap {
    let text = std::fs::read_to_string(repo_file(&format!("emulator-rs/data/osd/{board}.json")).unwrap()).unwrap();
    OsdMap::parse(&text).unwrap()
}

#[test]
fn the_osd_maps_parse_with_the_upg6_addresses() {
    for (board, _, draw, show, mv, ui, focus) in IMAGES {
        let m = map(board);
        assert_eq!((m.draw, m.show, m.move_window.map(|w| w.0)), (draw, show, Some(mv)), "{board}");
        assert_eq!((m.ui_state, m.focus_word), (Some(ui), Some(focus)), "{board}");
        assert_eq!(m.canvas, (3840, 2160), "{board}");
        assert!(OsdMap::for_board(board).is_none(), "{board}: data only, not registered in emu-osd");
    }
}

/// The walk's (draws as type and rectangle, marker UI states) on one image.
fn walk(board: &str, file: &str) -> Option<(Vec<String>, Vec<u64>)> {
    let image = repo_file(&format!("firmware-library/extracted/up3218k/{file}"))?;
    let dir = scratch(&format!("up3218k_{board}"));
    let (keys, log) = (dir.join("walk.keys"), dir.join("log.json"));
    std::fs::write(&keys, WALK).unwrap();
    let osd_map = repo_file(&format!("emulator-rs/data/osd/{board}.json")).unwrap();
    let o = emu(&[
        "keys",
        image.to_str().unwrap(),
        "--script",
        keys.to_str().unwrap(),
        "--lines",
        "none",
        "--osd-map",
        osd_map.to_str().unwrap(),
        "--osd-log",
        log.to_str().unwrap(),
    ]);
    assert_eq!(code(&o), 0, "{}", stdout(&o));
    let v: Value = serde_json::from_slice(&emu_core::dump::read(log).unwrap()).unwrap();
    let entries = v["entries"].as_array().unwrap();
    let draws = entries.iter().filter(|e| e["op"] == "draw").map(|e| format!("{} {}", e["type"], e["rect"])).collect();
    let ui = entries.iter().filter(|e| e["op"] == "mark").map(|e| e["ui"].as_u64().unwrap()).collect();
    Some((draws, ui))
}

#[test]
#[ignore = "boots about 126M instructions per image and runs 40,000 ticks, needs the local firmware library"]
fn both_images_give_the_same_key_walk() {
    let runs: Vec<_> = IMAGES.iter().filter_map(|(b, f, ..)| walk(b, f)).collect();
    if let [a, b] = &runs[..] {
        assert_eq!(a.1, [9, 15, 16, 16, 16, 9], "UI state at the markers");
        assert_eq!(a, b);
        assert!(!a.0.is_empty());
    }
}
