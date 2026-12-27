//! The menu text finder on a synthetic memory image (no vendor bytes): 210 generated glyphs, string tables for 6
//! languages, a page table.
use emu_osd_discover::menutext::{
    Glyphs, Mem, ROWS, decode_record, decode_strings, find_glyphs, find_page_tables, find_string_tables, render,
};

const BASE: u32 = 0x1000;

fn put16(v: &mut Vec<u8>, x: u16) {
    v.extend(x.to_le_bytes());
}

/// Glyph `i`: a bar `i % 9 + 1` pixels wide at column 3, six rows high (3 blank rows above, 9 below).
fn glyph(i: usize) -> Vec<u16> {
    let w = i % 9 + 1;
    let row = (((1u16 << w) - 1) << (12 - 3 - w)) & 0xfff;
    let (l, r) = (3u16, 12 - 3 - w as u16);
    vec![l << 4 | r, 0x3000, 0x6000 | row, 0x9000]
}

/// Records, a 6 byte gap, the offset table (n + 1 entries), then the string tables.
fn memory() -> (Vec<u8>, u32, u32) {
    let n = 210usize;
    let mut v = vec![];
    let mut offs = vec![0u16];
    for i in 0..n {
        let g = glyph(i);
        for &w in &g {
            put16(&mut v, w);
        }
        offs.push(offs.last().copied().unwrap_or(0) + g.len() as u16);
    }
    v.extend([0u8; 6]);
    let offsets_at = BASE + v.len() as u32;
    for &o in &offs {
        put16(&mut v, o);
    }
    while v.len() % 4 != 0 {
        v.push(0);
    }
    // blobs: 6 languages, each "A B 0 ff 01 C 0" (glyph codes 1, 2, then page 1 code 5)
    let blobs_at = BASE + v.len() as u32 + 6 * 8 + 4 * 16;
    let blob: [u8; 7] = [1, 2, 0, 0xff, 1, 5, 0];
    let table_at = BASE + v.len() as u32;
    for k in 0..6u32 {
        v.extend((blobs_at + 7 * k).to_le_bytes());
        put16(&mut v, 7);
        put16(&mut v, 0);
    }
    // page table: 16 words, 8 of them the table
    for i in 0..16 {
        v.extend(if i % 2 == 0 { table_at } else { 0 }.to_le_bytes());
    }
    v.extend(std::iter::repeat_n(blob, 6).flatten());
    (v, offsets_at, table_at)
}

#[test]
fn finds_and_decodes_glyphs() {
    let (bytes, offsets_at, _) = memory();
    let m = Mem::new(BASE, &bytes);
    let g = find_glyphs(&m).expect("glyph tables");
    assert_eq!((g.offsets_at, g.records_at, g.count), (offsets_at, BASE, 210));
    let gl = g.glyph(&m, 4).expect("glyph 4");
    assert_eq!(gl.bearings(), (3, 4));
    assert!(gl.header_matches_ink());
    assert_eq!(Glyphs::advance(&gl), 5);
    assert!(g.glyph(&m, 210).is_none());
}

#[test]
fn a_record_must_add_up_to_18_rows() {
    assert!(decode_record(&[0x33, 0x9000, 0x9000]).is_some_and(|g| g.rows.iter().all(|&r| r == 0)));
    assert!(decode_record(&[0x33, 0x9000, 0x8000]).is_none());
    assert!(decode_record(&[0x33, 0x9000, 0x0123, 0x9000]).is_none());
    assert!(decode_record(&[0x33, 0xa000, 0x9000]).is_none());
    assert_eq!(ROWS, 18);
}

#[test]
fn string_tables_page_tables_and_strings() {
    let (bytes, _, table_at) = memory();
    let m = Mem::new(BASE, &bytes);
    let tables = find_string_tables(&m, 6);
    assert_eq!(tables.len(), 1);
    assert_eq!((tables[0].at, tables[0].langs.len()), (table_at, 6));
    let pages = find_page_tables(&m, &tables);
    assert_eq!(pages.len(), 1);
    assert_eq!(pages[0].1.iter().filter(|&&x| x == table_at).count(), 8);
    let (p, l) = tables[0].langs[2];
    let blob = m.slice(p, usize::from(l)).expect("blob");
    assert_eq!(decode_strings(blob), vec![vec![1, 2], vec![0x100 + 5]]);
}

#[test]
fn render_trims_by_bearings() {
    let (bytes, _, _) = memory();
    let m = Mem::new(BASE, &bytes);
    let g = find_glyphs(&m).expect("glyph tables");
    // glyph 1 is a 2 pixel bar (advance 2), glyph 0 a 1 pixel bar (advance 1); bars on rows 3 to 8
    let rows = render(&g, &m, &[1, 0]);
    assert_eq!(rows.len(), 18);
    assert_eq!(rows[0], "...");
    assert_eq!(rows[3], "###");
    assert_eq!(rows[9], "...");
}

#[test]
fn the_text_source_block_has_addresses_and_counts_only() {
    use emu_osd_discover::menutext::find_page_tables;
    let (bytes, offsets_at, table_at) = memory();
    let m = Mem::new(BASE, &bytes);
    let g = find_glyphs(&m).expect("glyph tables");
    let tables = find_string_tables(&m, 6);
    let pages = find_page_tables(&m, &tables);
    let v = emu_osd_discover::textsource::describe(&g, &m, &tables, &pages);
    assert_eq!(v["glyphs"]["count"], 210);
    assert_eq!(v["glyphs"]["offsets_at"], format!("{offsets_at:#x}"));
    assert_eq!(v["string_tables"][0]["languages"], 6);
    assert_eq!(v["string_tables"][0]["strings_per_language"][0], 2);
    assert_eq!(v["page_tables"][0]["states"].as_array().map(Vec::len), Some(8));
    assert_eq!(v["page_tables"][0]["states"][0]["table"], format!("{table_at:#x}"));
    // page 1 code 5 is glyph 261, beyond the 210 glyphs, once per language
    assert_eq!(v["glyph_ids_beyond_table"], 6);
    assert_eq!(v["distinct_glyph_ids_used"], 3);
}
