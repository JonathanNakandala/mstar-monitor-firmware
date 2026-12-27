//! The Samsung Odyssey G5 menu reached with real key presses and no poke (menu flag and cursor move), and the LG 28MQ780
//! window system: why no real key opens it and the poke-assisted page table. Fixtures under `tests/menu_open/`, replayed offline
//! against the decoder (default tier); the same runs go live on the emulator (ignored tier, skipped without the images).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

#[path = "menu_open/live.rs"]
mod live;
#[path = "menu_open/walk.rs"]
mod walk;

use emu_keys::keymap::stored::{TapClass, classify, listed, parse_graph};
use std::collections::BTreeSet;
use walk::{MenuWalk, parse_menu_walk, parse_pages};

const BUILDS: [(&str, &str, &str); 2] = [
    (
        "1005.3",
        include_str!("menu_open/samsung-odyssey-g5_1005.3.graph"),
        include_str!("menu_open/samsung-odyssey-g5_1005.3.walk"),
    ),
    (
        "1012.1",
        include_str!("menu_open/samsung-odyssey-g5_1012.1.graph"),
        include_str!("menu_open/samsung-odyssey-g5_1012.1.walk"),
    ),
];
const LG_GRAPH: &str = include_str!("menu_open/lg-28mq780_3.03.graph");
const LG_PAGES: &str = include_str!("menu_open/lg-28mq780_3.03.pages");
/// Ticks of a hold that spans the expiry of timer 0x1b (50 polls of about 102 ticks after the press).
const OPEN_HOLD: u32 = 5_800;
/// Accepted ids per LG page that the decoder does not list (no navigation array, no key words).
const UNLISTED: [usize; 5] = [77, 1, 2, 8, 2];

fn walks() -> Vec<(&'static str, MenuWalk)> {
    BUILDS.iter().map(|(b, _, w)| (*b, parse_menu_walk(w).unwrap())).collect()
}

#[test]
fn samsung_menu_opens_without_a_poke_on_both_builds() {
    for (build, w) in walks() {
        assert_eq!((w.taps.len(), w.end), (17, 110_000), "{build}");
        // before the first tap the engine is in mode 4 (timer cycle 1, 0x1c, 4) with the menu closed
        assert_eq!((w.start.mode, w.start.flag, w.start.cursor, w.start.focus), (4, 0, 0, 0xffff), "{build}");
        // tap 1: code 0x10 in mode 4 is message 0x24, the mode-4 handler requests mode 3; focus 15 is on the page
        assert_eq!((w.taps[0].code.as_str(), w.taps[0].after.mode, w.taps[0].after.flag), ("10", 3, 0), "{build}");
        assert_eq!(w.taps[0].after.focus, 15, "{build}");
        // tap 2: code 0x0f held over the timer expiry opens the menu: flag set, cursor moved by the held key
        let open = &w.taps[1];
        assert_eq!(open.code, "0f", "{build}");
        assert!(open.hold >= OPEN_HOLD, "{build}: the key stays down past the timer");
        assert_eq!((open.after.mode, open.after.flag), (1, 1), "{build}");
        assert!(open.after.cursor > 0, "{build}: the cursor advanced while 0x0f was held");
        // the flag stays set for the rest of the walk; the cursor takes at least four distinct values
        assert!(w.taps[1..].iter().all(|t| t.after.flag == 1), "{build}");
        let cursors: BTreeSet<u32> = w.taps.iter().map(|t| t.after.cursor).collect();
        assert!(cursors.len() >= 4 && cursors.iter().all(|c| *c <= 4), "{build}: {cursors:?}");
        let modes: BTreeSet<usize> = w.taps.iter().map(|t| t.after.mode).collect();
        assert_eq!(modes, BTreeSet::from([1, 3, 27]), "{build}");
    }
}

#[test]
fn samsung_builds_agree_on_pages_and_focus_and_sit_a_constant_apart() {
    let w = walks();
    let (a, b) = (&w[0].1, &w[1].1);
    let key = |m: &MenuWalk| {
        m.taps.iter().map(|t| (t.tick, t.code.clone(), t.after.mode, t.after.flag, t.after.focus)).collect::<Vec<_>>()
    };
    assert_eq!(key(a), key(b), "mode, menu flag and focus are the same on both builds at every tap");
    // mode, flag and cursor words of 1012.1 sit 0x3360 above 1005.3; the focus half word 0x3318 above
    let apart: Vec<u32> = (0..4).map(|i| b.addrs[i] - a.addrs[i]).collect();
    assert_eq!(apart, [0x3360, 0x3318, 0x3360, 0x3360]);
}

#[test]
fn samsung_menu_walk_is_explained_by_the_decoder() {
    for ((build, graph, _), (_, w)) in BUILDS.iter().zip(walks()) {
        let model = parse_graph(graph).unwrap();
        let mut before = (w.start.mode, w.start.focus);
        let mut t = [0usize; 4];
        for tap in &w.taps {
            let after = (tap.after.mode, tap.after.focus);
            assert!(
                listed(&model, after.0, after.1),
                "{build}: focus {} on page {} is not a decoder window",
                after.1,
                after.0
            );
            t[match classify(&model, before, after) {
                TapClass::Unchanged => 0,
                TapClass::PageChange => 1,
                TapClass::PeerMove => 2,
                TapClass::Unexplained => 3,
            }] += 1;
            before = after;
        }
        assert_eq!(t[3], 0, "{build}: unexplained moves");
        assert_eq!(t, TALLY, "{build}: unchanged, page changes, peer moves, unexplained");
        // pages 3 and 27: the focused windows 15 and 19 have key words and no navigation array (executor-driven)
        assert!(model.page(3).unwrap().nav[15].is_none() && model.keys_of(3, 15).is_some(), "{build}");
        assert!(model.page(27).unwrap().nav[19].is_none() && model.keys_of(27, 19).is_some(), "{build}");
    }
}

const TALLY: [usize; 4] = [5, 6, 6, 0];

#[test]
fn lg_page_table_is_assisted_and_the_decoder_covers_only_part_of_it() {
    let model = parse_graph(LG_GRAPH).unwrap();
    let pages = parse_pages(LG_PAGES).unwrap();
    assert_eq!(pages.iter().map(|p| p.page).collect::<Vec<_>>(), [1, 2, 3, 4, 5]);
    let state: Vec<u32> = pages.iter().map(|p| p.state).collect();
    assert_eq!(state, [3, 3, 2, 2, 2], "pages 3 to 5 stay in state 2 (opening)");
    assert_eq!(pages.iter().map(|p| p.open).collect::<Vec<_>>(), [16, 0xffff, 0xffff, 0xffff, 0xffff]);
    assert_eq!(pages.iter().map(|p| p.accepted.len()).collect::<Vec<_>>(), [104, 1, 2, 8, 2]);
    // the windows earlier work walked (page 1) are all accepted by SetFocus
    for id in [16u16, 19, 22, 25, 28, 31, 34, 55, 57, 59] {
        assert!(pages[0].accepted.contains(&id), "{id}");
        assert!(listed(&model, 1, id), "{id}");
    }
    // the windows earlier work saw refused are not
    assert!(![84u16, 96, 115].iter().any(|id| pages[0].accepted.contains(id)));
    // accepted ids the decoder does not list: what it cannot predict (no navigation array, no key words)
    let unlisted: Vec<usize> =
        pages.iter().map(|p| p.accepted.iter().filter(|id| !listed(&model, p.page, **id)).count()).collect();
    assert_eq!(unlisted, UNLISTED);
}

#[test]
fn sidecar_rows_are_graded_latches_outside_the_protected_register_spans() {
    let text = include_str!("../../../data/boards/registers/lg-28mq780.menu_open.registers.json");
    let spans = [
        (0xa020_1cf0u32, 0xa020_1d10u32),
        (0xa020_0a80, 0xa020_0aa0),
        (0xa020_6600, 0xa020_6800),
        (0xa02e_0400, 0xa02e_0600),
        (0xa02e_6000, 0xa02e_6200),
    ];
    let mut rows = 0;
    for line in text.lines().filter(|l| l.contains("\"0xa0")) {
        let addr = u32::from_str_radix(&line.split('"').nth(1).unwrap()[2..], 16).unwrap();
        assert!(spans.iter().all(|(lo, hi)| addr < *lo || addr >= *hi), "{addr:#x}");
        assert!(line.contains("\"grade\":\"U\"") && line.contains("\"note\""), "{line}");
        rows += 1;
    }
    assert_eq!(rows, 24);
}

#[test]
fn parsers_reject_what_they_cannot_read() {
    assert!(parse_menu_walk("tap 1 0f 5 1 1\n").is_err());
    assert!(parse_menu_walk("nonsense\n").is_err());
    assert!(parse_pages("page 1 limit x\n").is_err());
}

#[test]
#[ignore = "boots both Samsung G5 builds"]
fn samsung_live_menu_walks_equal_the_fixtures() {
    for (build, w) in walks() {
        let Some(image) = live::library("samsung-odyssey-g5-lc34g55t", build) else { return };
        let (start, seen) = live::samsung(&image, &w);
        assert_eq!(start, w.start, "{build}");
        let want: Vec<_> = w.taps.iter().map(|t| t.after).collect();
        assert_eq!(seen, want, "{build}: mode, flag, cursor and focus after every tap");
    }
}

#[test]
#[ignore = "boots the LG 3.03 image once per page"]
fn lg_live_page_table_equals_the_fixture() {
    let Some(image) = live::library("lg-28mq780", "lg-28mq780_3.03") else { return };
    let counts = [396u32, 50, 4, 10, 3];
    for p in parse_pages(LG_PAGES).unwrap() {
        let Some(got) = live::lg_page(&image, p.page, p.limit, counts[p.page - 1]) else { return };
        assert_eq!(got, p, "page {}", p.page);
    }
}

#[test]
#[ignore = "boots the LG 3.03 image and sends 214 real key frames"]
fn lg_live_real_key_ids_41_to_255_never_reach_the_window_engine_or_set_the_ui_flag() {
    let Some(image) = live::library("lg-28mq780", "lg-28mq780_3.03") else { return };
    // id 0x43 is left out: with 100-tick slices it ends in a bad pointer in the text routine 0x273fa4 (see the report)
    let ids: Vec<u16> = (41..256).filter(|i| *i != 0x43).collect();
    let Some((hits, flag_writes)) = live::lg_sweep(&image, &ids) else { return };
    assert_eq!((hits, flag_writes), (0, 0), "no page open, no dispatcher, no SetFocus; 0x5376f8 never written");
}
