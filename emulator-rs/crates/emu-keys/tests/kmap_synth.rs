//! Default-tier tests: the key-map decoder on synthetic structures (no firmware).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::keymap::anchors::{IndexedTable, sweep};
use emu_keys::keymap::graph::{check, stats};
use emu_keys::keymap::image::AppImage;
use emu_keys::keymap::sim::{ActionModel, DirVks, Outcome, explaining_slots, press};
use emu_keys::keymap::vk::{action_histogram, histogram};
use emu_keys::keymap::walk::{Step, Verdict, consistent_pages, replay};
use emu_keys::keymap::windows::{NO_WINDOW, read_key_array, read_nav};
use emu_keys::keymap::{NoWindowList, find};

const BASE: u32 = 0x1000;

struct Img(Vec<u8>);

impl Img {
    fn put32(&mut self, at: u32, v: u32) {
        let o = (at - BASE) as usize;
        self.0[o..o + 4].copy_from_slice(&v.to_le_bytes());
    }
    fn put16(&mut self, at: u32, v: u16) {
        let o = (at - BASE) as usize;
        self.0[o..o + 2].copy_from_slice(&v.to_le_bytes());
    }
    fn window(&mut self, at: u32, class: u8, state: u8, nav: u32, key: u32) {
        self.0[(at - BASE) as usize] = class;
        self.0[(at - BASE) as usize + 8] = state;
        self.put32(at + 12, nav);
        self.put32(at + 16, key);
    }
    fn row(&mut self, at: u32, n: u32, list: u32) {
        for (o, v) in [(0, n), (4, list), (8, list), (0x10, 0), (0x14, 0), (0x18, 0), (0x1c, 800), (0x20, 600)] {
            self.put32(at + o, v);
        }
    }
}

const TABLE: u32 = BASE + 0x100;
const LIST1: u32 = BASE + 0x400;
const LIST2: u32 = BASE + 0x500;
const NAVS: u32 = BASE + 0x600; // 8 bytes each, halfword aligned
const KEYS: u32 = BASE + 0x700;

/// Two pages: page 1 has a mainframe and a ring of three items with a key array; page 2 has two windows, no keys.
fn synthetic() -> Vec<u8> {
    let mut m = Img(vec![0; 0x800]);
    m.0[(TABLE - BASE) as usize + 0x26] = 1; // the dummy row keeps a flag byte
    m.row(TABLE + 0x30, 4, LIST1);
    m.row(TABLE + 0x60, 2, LIST2);
    for (i, ids) in [[3, 2, 1, 1], [1, 3, 2, 2], [2, 1, 3, 3]].iter().enumerate() {
        for (s, id) in ids.iter().enumerate() {
            m.put16(NAVS + 8 * i as u32 + 2 * s as u32, *id);
        }
    }
    m.window(LIST1, 0, 1, 0, 0);
    for i in 0..3 {
        m.window(LIST1 + 20 * (i + 1), 2, 131, NAVS + 8 * i, KEYS);
    }
    m.window(LIST2, 0, 1, 0, 0);
    for (s, id) in [0u16, 0, 1, 1].iter().enumerate() {
        m.put16(NAVS + 0x32 + 2 * s as u32, *id); // a nav array at 2 mod 4: halfword aligned only
    }
    m.window(LIST2 + 20, 2, 131, NAVS + 0x32, 0);
    for (i, (vk, action)) in [(14u32, 687u32), (18, 688), (36, 20), (17, 1), (67, 5)].iter().enumerate() {
        m.put32(KEYS + 4 * i as u32, vk | action << 16);
    }
    m.0
}

fn img(bytes: &[u8]) -> AppImage<'_> {
    AppImage::new(bytes, BASE)
}

#[test]
fn finds_the_table_and_decodes_pages_windows_nav_and_keys() {
    let bytes = synthetic();
    let found = find(&img(&bytes)).unwrap();
    assert_eq!((found.table.base, found.table.stride, found.table.rows.len()), (TABLE, 0x30, 2));
    assert_eq!(found.model.pages[0].windows.len(), 4);
    assert_eq!(found.model.pages[1].windows.len(), 2);
    assert_eq!(found.model.pages[0].nav[2], Some([1, 3, 2, 2]));
    assert_eq!(found.model.keys_of(1, 1).unwrap().len(), 5);
    assert!(check(&found.model).clean(), "{:?}", check(&found.model));
    assert_eq!(histogram(&found.model).into_iter().collect::<Vec<_>>(), [(14, 1), (17, 1), (18, 1), (36, 1), (67, 1)]);
    assert_eq!(action_histogram(&found.model).len(), 5);
}

#[test]
fn graph_counts_a_ring_with_clamped_left_and_right() {
    let bytes = synthetic();
    let found = find(&img(&bytes)).unwrap();
    let g = stats(&found.model.pages[0]);
    assert_eq!(
        (g.windows, g.nodes, g.edges, g.clamps, g.back_linked, g.reached),
        (4, 3, [3, 3, 0, 0], [0, 0, 3, 3], 3, 3)
    );
}

#[test]
fn the_simulator_follows_actions_then_arrows() {
    let bytes = synthetic();
    let found = find(&img(&bytes)).unwrap();
    let (am, dirs) = (ActionModel::dell_prior(), DirVks::dell());
    let p = |page, focus, vk| press(&found.model, &am, &dirs, page, focus, vk);
    assert_eq!(p(1, 1, 18), Outcome::Moved(2), "slot 1 of window 1");
    assert_eq!(p(1, 1, 14), Outcome::Moved(3), "up from the first item wraps in this ring");
    assert_eq!(p(1, 2, 36), Outcome::Unresolved(20), "an action outside the model is reported, not guessed");
    assert_eq!(p(1, 2, 17), Outcome::Closes);
    assert_eq!(p(1, 2, 99), Outcome::Ignored);
    assert_eq!(p(1, NO_WINDOW, 18), Outcome::NoWindow);
    assert_eq!(
        p(1, 0, 18),
        Outcome::Stayed,
        "the mainframe has neither keys nor navigation: the arrow fallback finds no array"
    );
}

#[test]
fn a_window_without_a_key_array_follows_the_arrow_fallback() {
    let bytes = synthetic();
    let found = find(&img(&bytes)).unwrap();
    let (am, dirs) = (ActionModel::dell_prior(), DirVks::dell());
    assert_eq!(found.model.pages[1].nav[1], Some([0, 0, 1, 1]));
    assert_eq!(press(&found.model, &am, &dirs, 2, 1, 18), Outcome::Moved(0));
    assert_eq!(explaining_slots(&found.model, 2, 1, 0), [0, 1]);
}

#[test]
fn direction_keys_are_learned_from_the_navigation_actions() {
    let bytes = synthetic();
    let found = find(&img(&bytes)).unwrap();
    let learned = DirVks::infer(&found.model, &ActionModel::dell_prior());
    assert_eq!((learned.slot(14), learned.slot(18), learned.slot(36)), (Some(0), Some(1), None));
}

#[test]
fn a_walk_replays_and_unresolved_steps_take_the_stored_focus() {
    let bytes = synthetic();
    let found = find(&img(&bytes)).unwrap();
    let (am, dirs) = (ActionModel::dell_prior(), DirVks::dell());
    let step = |vk, focus| Step { key: "k", vk, focus, page: 1 };
    let walk = [step(36, 1), step(18, 2), step(18, 3), step(14, 2)];
    let r = replay(&found.model, &am, &dirs, 1, &walk);
    assert_eq!(r.counts(), (3, 0, 1));
    assert_eq!(r.steps[0].1, Verdict::Assisted(Outcome::NoWindow));
    assert_eq!(consistent_pages(&found.model, &am, &dirs, &walk)[0], 1);
    let wrong = [step(36, 1), step(18, 3)];
    assert_eq!(replay(&found.model, &am, &dirs, 1, &wrong).counts().1, 1, "a wrong focus is a mismatch");
}

#[test]
fn key_arrays_use_seven_bit_keys_and_must_terminate() {
    let mut m = Img(vec![0; 0x40]);
    m.put32(BASE, 0x43 | 7 << 16); // 67 does not fit 6 bits
    m.put32(BASE + 4, 0x0e | 0x80 | 1 << 16); // a stray bit inside the gap 7..16
    let bytes = m.0.clone();
    let (events, stray) = read_key_array(&img(&bytes), BASE).unwrap();
    assert_eq!((events.iter().map(|e| (e.vk, e.action)).collect::<Vec<_>>(), stray), (vec![(67, 7), (14, 1)], 1));
    let full = vec![0xffu8; 0x400];
    assert!(read_key_array(&img(&full), BASE).is_none(), "no terminator inside the guard");
    assert!(read_nav(&img(&bytes), BASE + 0x3e).is_none(), "a nav array that leaves the image");
}

#[test]
fn a_bad_window_pointer_cuts_the_page_and_is_counted() {
    let mut bytes = synthetic();
    let o = (LIST1 + 20 * 2 - BASE) as usize + 16;
    bytes[o..o + 4].copy_from_slice(&0xdead_0000u32.to_le_bytes());
    let found = find(&img(&bytes));
    // the page-1 row still scans, the decode counts the bad window and refuses the candidate
    assert_eq!(found, Err(NoWindowList { candidates: 1 }));
}

#[test]
fn flat_or_random_data_has_no_window_list() {
    let zero = vec![0u8; 0x4000];
    assert_eq!(find(&img(&zero)).unwrap_err().candidates, 0);
    let mut x = 0x1234_5678u32;
    let noise: Vec<u8> = (0..0x8000)
        .map(|_| {
            x = x.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
            (x >> 24) as u8
        })
        .collect();
    assert!(find(&img(&noise)).is_err());
    let flat: Vec<u8> = (0..0x4000u32).map(|i| (i % 7) as u8).collect(); // a state-byte-like table, no pointers
    let e = find(&img(&flat)).unwrap_err();
    assert!(e.to_string().starts_with("no window list found"));
}

#[test]
fn the_code_anchor_reads_stride_base_and_field_from_an_indexed_load() {
    // ori r7,r0,0x30 ; mul r7,r3,r7 ; movhi r6,0x3f ; addi r6,r6,-0x44 ; add r7,r6 ; lwz r3,0x4(r7)
    let code: Vec<u8> = [
        &[0x50, 0xe0, 0x30][..],
        &[0x40, 0xe3, 0x3b],
        &[0xc0, 0xc0, 0x07, 0xe1],
        &[0xfc, 0xc6, 0xff, 0xbc],
        &[0x8c, 0xe6],
        &[0x0c, 0x67, 0x06],
    ]
    .concat();
    let a = sweep(&AppImage::new(&code, 0x29_7d3a), &[]);
    assert_eq!(a.indexed, [IndexedTable { site: 0x29_7d3a + 16, base: Some(0x3e_ffbc), stride: 0x30, field: 4 }]);
}
