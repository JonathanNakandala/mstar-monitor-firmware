//! Default-tier tests: the parameterised decoder on synthetic structures, one image per layout variant (endianness,
//! virtual-key width, window record size), auto-detection, and the flat-model finders on synthetic data.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::keymap::flat::{StrPageTable, StrTable, page_tables, string_tables};
use emu_keys::keymap::graph::check;
use emu_keys::keymap::image::AppImage;
use emu_keys::keymap::variant::{DELL_WIN, PACKED_WIN, Params};
use emu_keys::keymap::vk::histogram;
use emu_keys::keymap::{detect, find, find_with};

const BASE: u32 = 0x1000;
const TABLE: u32 = BASE + 0x100;
const LIST1: u32 = BASE + 0x400;
const LIST2: u32 = BASE + 0x500;
const NAVS: u32 = BASE + 0x600;
const KEYS: u32 = BASE + 0x700;

struct Gen {
    m: Vec<u8>,
    big: bool,
}

impl Gen {
    fn put32(&mut self, at: u32, v: u32) {
        let o = (at - BASE) as usize;
        let b = if self.big { v.to_be_bytes() } else { v.to_le_bytes() };
        self.m[o..o + 4].copy_from_slice(&b);
    }
    fn put16(&mut self, at: u32, v: u16) {
        let o = (at - BASE) as usize;
        let b = if self.big { v.to_be_bytes() } else { v.to_le_bytes() };
        self.m[o..o + 2].copy_from_slice(&b);
    }
    fn row(&mut self, at: u32, n: u32, list: u32) {
        for (o, v) in [(0, n), (4, list), (8, list), (0x10, 0), (0x14, 0), (0x18, 0), (0x1c, 800), (0x20, 600)] {
            self.put32(at + o, v);
        }
    }
    fn window(&mut self, p: &Params, at: u32, class: u8, nav: u32, key: u32) {
        let l = p.win;
        self.m[(at - BASE + l.class) as usize] = class;
        self.m[(at - BASE + l.state) as usize] = 1;
        self.put32(at + l.nav, nav);
        self.put32(at + l.key, key);
    }
}

/// Two pages built with the layout of `p`: a mainframe plus a ring of three items with a key array on page 1.
fn build(p: &Params) -> Vec<u8> {
    let mut g = Gen { m: vec![0; 0x800], big: p.big_endian };
    g.m[(TABLE - BASE) as usize + 0x26] = 1;
    g.row(TABLE + 0x30, 4, LIST1);
    g.row(TABLE + 0x60, 2, LIST2);
    for (i, ids) in [[3u16, 2, 1, 1], [1, 3, 2, 2], [2, 1, 3, 3]].iter().enumerate() {
        for (s, id) in ids.iter().enumerate() {
            g.put16(NAVS + 8 * i as u32 + 2 * s as u32, *id);
        }
    }
    g.window(p, LIST1, 0, 0, 0);
    for i in 0..3 {
        g.window(p, LIST1 + p.win.stride * (i + 1), 2, NAVS + 8 * i, KEYS);
    }
    for (s, id) in [0u16, 0, 1, 1].iter().enumerate() {
        g.put16(NAVS + 0x32 + 2 * s as u32, *id); // halfword aligned only
    }
    g.window(p, LIST2, 0, 0, 0);
    g.window(p, LIST2 + p.win.stride, 2, NAVS + 0x32, 0);
    let mut keys = vec![(14u32, 687u32), (18, 688), (36, 20), (17, 1)];
    if p.vk_bits >= 7 {
        keys.push((67, 5)); // does not fit 6 bits
    }
    for (i, (vk, action)) in keys.iter().enumerate() {
        g.put32(KEYS + 4 * i as u32, vk | action << p.action_shift);
    }
    g.m
}

#[test]
fn every_variant_round_trips_through_the_detector() {
    for p in Params::variants() {
        let bytes = build(&p);
        let img = AppImage::new(&bytes, BASE);
        let found = detect(&img);
        let ok = found.iter().find(|f| f.params == p).unwrap_or_else(|| panic!("{} not detected", p.label()));
        assert_eq!((ok.table.base, ok.table.stride, ok.table.rows.len()), (TABLE, 0x30, 2), "{}", p.label());
        assert_eq!(ok.model.pages[0].windows.len(), 4, "{}", p.label());
        assert_eq!(ok.model.pages[0].nav[2], Some([1, 3, 2, 2]), "{}", p.label());
        assert!(check(&ok.model).clean(), "{}: {:?}", p.label(), check(&ok.model));
        let vks: Vec<u8> = histogram(&ok.model).keys().copied().collect();
        assert_eq!(vks, if p.vk_bits >= 7 { vec![14, 17, 18, 36, 67] } else { vec![14, 17, 18, 36] }, "{}", p.label());
        assert!(
            found.iter().all(|f| f.params.big_endian == p.big_endian),
            "{}: the other byte order decodes nothing",
            p.label()
        );
        if p.vk_bits >= 7 {
            assert_eq!(found[0].params, p, "{}: the data decide among the variants", p.label());
        }
    }
}

#[test]
fn the_dell_layout_is_the_default_variant() {
    let bytes = build(&Params::DELL);
    let img = AppImage::new(&bytes, BASE);
    let f = find(&img).unwrap();
    assert_eq!(f.params, Params::DELL);
    assert_eq!(f.model.stride(), 20);
    assert_eq!(detect(&img)[0].model, f.model, "the detector reads the same model");
}

#[test]
fn a_foreign_layout_is_not_read_with_the_dell_parameters() {
    let big = Params { big_endian: true, ..Params::variants()[2] };
    let bytes = build(&big);
    assert!(find_with(&AppImage::new(&bytes, BASE), &Params::DELL).is_err(), "big endian is not little endian");
    let packed = Params { win: PACKED_WIN, ..Params::DELL };
    let bytes = build(&packed);
    assert!(find_with(&AppImage::new(&bytes, BASE), &Params::DELL).is_err(), "a 16-byte record is not a 20-byte one");
    assert!(find_with(&AppImage::new(&bytes, BASE), &packed).is_ok());
    assert_eq!(PACKED_WIN.stride, 16);
    assert_eq!(DELL_WIN.stride, 20);
}

#[test]
fn the_image_view_reads_both_byte_orders() {
    let b = [0x12, 0x34, 0x56, 0x78];
    let le = AppImage::new(&b, 0);
    let be = le.with_big_endian(true);
    assert_eq!((le.u16(0), le.u32(0)), (Some(0x3412), Some(0x7856_3412)));
    assert_eq!((be.u16(0), be.u32(0)), (Some(0x1234), Some(0x1234_5678)));
    assert!(be.is_big_endian() && !le.is_big_endian());
}

#[test]
fn flat_data_has_no_window_list_in_any_variant() {
    let flat: Vec<u8> = (0..0x4000u32).map(|i| (i % 7) as u8).collect();
    assert!(detect(&AppImage::new(&flat, BASE)).is_empty());
}

/// Language-record tables and a page table naming them, laid out by hand.
fn string_image() -> (Vec<u8>, Vec<u32>) {
    let mut m = vec![0u8; 0x2000];
    let put32 = |m: &mut Vec<u8>, at: u32, v: u32| m[(at - BASE) as usize..][..4].copy_from_slice(&v.to_le_bytes());
    let mut starts = Vec::new();
    let mut blob = BASE + 0x1800;
    for t in 0..3u32 {
        let base = BASE + 0x100 + t * 0x80;
        starts.push(base);
        for r in 0..5u32 {
            let len = 0x10 + r * 2;
            put32(&mut m, base + 8 * r, blob);
            m[(base + 8 * r + 4 - BASE) as usize..][..2].copy_from_slice(&(len as u16).to_le_bytes());
            blob += len;
        }
    }
    (m, starts)
}

#[test]
fn language_record_runs_and_the_state_indexed_page_table_are_found() {
    let (mut m, starts) = string_image();
    let table = BASE + 0x600;
    for (i, e) in
        [0, 0, starts[0], starts[1], 0, starts[2], starts[0], starts[1], starts[2], 0, starts[1], starts[0], starts[2]]
            .iter()
            .enumerate()
    {
        m[(table - BASE) as usize + 4 * i..][..4].copy_from_slice(&e.to_le_bytes());
    }
    let img = AppImage::new(&m, BASE);
    let tables = string_tables(&img);
    assert_eq!(tables, starts.iter().map(|b| StrTable { base: *b, records: 5 }).collect::<Vec<_>>());
    let pages = page_tables(&img, &tables);
    assert_eq!(pages, [StrPageTable { first: table + 8, entries: 11, non_zero: 9, distinct: 3 }]);
}

#[test]
fn a_short_chain_or_a_broken_chain_is_not_a_string_table() {
    let (mut m, starts) = string_image();
    // break the chain of the first table at record 2: the run is 2 records long, below the minimum
    let at = (starts[0] - BASE) as usize + 16;
    m[at..at + 4].copy_from_slice(&(BASE + 0x1000).to_le_bytes());
    let tables = string_tables(&AppImage::new(&m, BASE));
    assert_eq!(tables.len(), 2);
    assert!(page_tables(&AppImage::new(&vec![0u8; 0x400], BASE), &tables).is_empty());
}
