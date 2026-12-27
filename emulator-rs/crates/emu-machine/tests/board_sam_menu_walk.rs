//! The Samsung G5 register rows the menus need (capture engine 0x130c), and an ignored-tier walk of the menus with
//! real key events, in learn mode on top of the board's own table, which lists every register the table lacks with the key
//! path that first reached it. Offline, emulator only; the walks skip without the image.
//! `SAM_WALK_STATES` (default 120) bounds the states expanded, `SAM_WALK_DEPTH` (default 12) the keys after
//! `SAM_WALK_PREFIX`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

use emu_machine::embedded;

#[path = "samsung_walk/mod.rs"]
mod walk;

/// Reviewed read-only rows: handle 0x171502 and the two bytes of 0x1732ca (second-port HDMI status).
const READ_ONLY: [u32; 3] = [0xa02e_2a04, 0xa02e_6594, 0xa02e_6595];

/// The rows: the bytes of handles 0x130c06, 0e, 20, 24 to 2b, 32, 53 and 54 (16-bit registers: both bytes).
const ROWS: [(u32, bool); 19] = [
    (0xa026_180c, true),
    (0xa026_181c, false),
    (0xa026_181d, false),
    (0xa026_1840, true),
    (0xa026_1848, false),
    (0xa026_1849, false),
    (0xa026_184c, false),
    (0xa026_184d, false),
    (0xa026_1850, false),
    (0xa026_1851, false),
    (0xa026_1854, false),
    (0xa026_1855, false),
    (0xa026_1864, true),
    (0xa026_18a5, true),
    (0xa026_18a8, true),
    (0xa026_18a9, true),
    // main menu entries: PM GPIO input 0x0442 and the pin-group bits 0x101dc0, 0x101de0
    (0xa000_0884, false),
    (0xa020_3b80, true),
    (0xa020_3bc0, true),
];

#[test]
fn samsung_table_has_the_menu_rows() {
    let table = embedded("samsung-odyssey-g5").unwrap().load_table().unwrap();
    for (a, writes) in ROWS {
        let row = table.get(a).unwrap_or_else(|| panic!("{a:#010x}: no row"));
        assert!(table.allows(a, emu_bus::Kind::Read, 0), "{a:#010x} {row:?}");
        assert!(!writes || table.allows(a, emu_bus::Kind::Write, 0), "{a:#010x} {row:?}");
    }
    for a in READ_ONLY {
        assert!(table.allows(a, emu_bus::Kind::Read, 0), "{a:#010x}: no read row");
        assert!(!table.allows(a, emu_bus::Kind::Write, 0), "{a:#010x}: read only");
    }
}

/// The action that stopped the window (flight recorder `report_6`): the source list, the other input, Enter.
#[test]
#[ignore = "boots both Samsung images"]
fn selecting_the_other_input_touches_only_listed_registers() {
    let keys = ["10", "0c", "hold0f", "0c", "04", "10"];
    for (image, build) in [("1005.3", &walk::B1005), ("1012.1", &walk::B1012)] {
        let found = walk::path(&format!("samsung-odyssey-g5-lc34g55t_{image}"), build, &keys);
        if let Some(found) = found {
            assert!(found.is_empty(), "{image}: {found:x?}");
        }
    }
}

#[test]
#[ignore = "walks the Samsung 1005.3 menus (many minutes)"]
fn samsung_1005_3_menus_touch_only_listed_registers() {
    walk::check("samsung-odyssey-g5-lc34g55t_1005.3", &walk::B1005);
}

#[test]
#[ignore = "walks the Samsung 1012.1 menus (many minutes)"]
fn samsung_1012_1_menus_touch_only_listed_registers() {
    walk::check("samsung-odyssey-g5-lc34g55t_1012.1", &walk::B1012);
}

/// Entering the items of the main menu: the pin-group functions 0x2751f2 and 0x27525e and the pin follower 0x275195.
#[test]
#[ignore = "boots the Samsung 1005.3 image"]
fn main_menu_items_touch_only_listed_registers() {
    let keys = ["10", "04", "10", "10", "10", "10"];
    if let Some(found) = walk::path("samsung-odyssey-g5-lc34g55t_1005.3", &walk::B1005, &keys) {
        assert!(found.is_empty(), "{found:x?}");
    }
}
