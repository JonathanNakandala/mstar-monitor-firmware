//! On the real images: the glyph tables and the string tables are found by structure in the booted application's
//! memory, with the counts the report states. Ignored tier: needs the local firmware library (the GP27U boots in learn mode).
//! Asserts counts and addresses only.

#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use emu_osd_discover::menutext::{Mem, decode_strings, find_glyphs, find_page_tables, find_string_tables};
use emu_osd_discover::uistate::read_region;
use emu_osd_discover::walk;
use std::path::PathBuf;

fn image(rel: &str) -> Option<Vec<u8>> {
    emu_core::dump::read(
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/mstar/mst9u4").join(rel),
    )
    .ok()
}

/// (glyph count, offsets address, string tables, page table address, entries, non-zero entries, state to table pairs)
fn found(flash: &[u8], learn: bool, states: &[usize]) -> (usize, u32, usize, u32, usize, usize, Vec<Option<u32>>) {
    let b = walk::boot(flash, None, learn).unwrap();
    let ram = read_region(&b.machine, 0x20_0000, 0x60_0000);
    let m = Mem::new(0x20_0000, &ram);
    let g = find_glyphs(&m).unwrap();
    let tables = find_string_tables(&m, 6);
    let pages = find_page_tables(&m, &tables);
    assert_eq!(pages.len(), 1);
    let (at, v) = &pages[0];
    // every language blob of every table decodes and every glyph id is in the glyph table, but for the one id noted in the report
    let beyond: usize = tables
        .iter()
        .flat_map(|t| t.langs.iter())
        .flat_map(|&(p, l)| decode_strings(m.slice(p, usize::from(l)).unwrap()))
        .flatten()
        .filter(|&id| usize::from(id) >= g.count)
        .count();
    assert!(beyond <= 1, "{beyond} glyph ids beyond the table");
    (
        g.count,
        g.offsets_at,
        tables.len(),
        *at,
        v.len(),
        v.iter().filter(|&&x| x != 0).count(),
        states.iter().map(|&s| v.get(s).copied()).collect(),
    )
}

#[test]
#[ignore = "needs the firmware library image"]
fn ktc_menu_text_tables() {
    let Some(flash) = image("ktc-m27p20p/ktc-m27p20p_M2720-2.0.3A_update-image_e1c8ae48a9ad.bin") else { return };
    // UI states 0x18, 0x1b, 0x1c are the exit, raw_04 and raw_08 pages of the key walk
    let r = found(&flash, false, &[0x18, 0x1b, 0x1c]);
    assert_eq!((r.0, r.1, r.2, r.3, r.4, r.5), (1067, 0x3a_4c56, 21, 0x33_be58, 45, 31));
    assert_eq!(r.6, [Some(0x3a_5c78), Some(0x3a_988c), Some(0x3a_71dc)]);
}

#[test]
#[ignore = "needs the firmware library image"]
fn gp27u_menu_text_tables() {
    let Some(flash) = image("cooler-master-gp27u/cooler-master-gp27u_1.45_update-image_b9695ae252f7.bin") else {
        return;
    };
    let r = found(&flash, true, &[0x16, 0x28]);
    assert_eq!((r.0, r.1, r.2, r.3, r.4, r.5), (1231, 0x3b_1640, 16, 0x34_3f04, 49, 35));
    assert_eq!(r.6, [Some(0x3b_2b00), Some(0x3b_9c3c)]);
}
