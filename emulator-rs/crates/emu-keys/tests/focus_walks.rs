//! Focus walks on the LG 28MQ780 and the Samsung Odyssey G5 (both builds), stored as text fixtures under
//! `tests/focus/` and replayed offline against the decoder's own structures (default tier); the same walks run live on the
//! emulator (ignored tier, skipped when the firmware-library images are absent).
//!
//! LG: the window system is opened on page 1 by a labelled poke and the firmware's own page-event dispatcher moves the
//! focus; real key ids never move it. Samsung: real key presses move the mode (page) and focus words, no poke.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

#[path = "focus/live.rs"]
mod live;

use emu_keys::keymap::graph::{check, stats};
use emu_keys::keymap::sim::{ActionModel, DirVks, Outcome, explaining_slots, press};
use emu_keys::keymap::stored::{
    TapClass, TapWalk, action_of, classify, listed, parse_event_walk, parse_graph, parse_tap_walk,
};
use emu_keys::keymap::walk::{Step, Verdict, replay};
use emu_keys::keymap::windows::NO_WINDOW;
use std::collections::BTreeSet;

const LG_GRAPH: &str = include_str!("focus/lg-28mq780_3.03.page1.graph");
const MOVED: usize = 71;
const CLAMPED: usize = 38;
const DISTINCT: usize = 10;
const LG_WALK: &str = include_str!("focus/lg-28mq780_3.03.walk");
const SAM: [(&str, &str, &str); 2] = [
    (
        "1005.3",
        include_str!("focus/samsung-odyssey-g5_1005.3.graph"),
        include_str!("focus/samsung-odyssey-g5_1005.3.walk"),
    ),
    (
        "1012.1",
        include_str!("focus/samsung-odyssey-g5_1012.1.graph"),
        include_str!("focus/samsung-odyssey-g5_1012.1.walk"),
    ),
];

/// `(matches, mismatches, assisted)` of the walk replayed from the focus after the open, with the Dell action model.
fn lg_counts() -> (usize, usize, usize) {
    let model = parse_graph(LG_GRAPH).unwrap();
    let walk = parse_event_walk(LG_WALK).unwrap();
    let (am, dirs) = (ActionModel::dell_prior(), DirVks::dell());
    let (mut focus, mut c) = (walk.open, (0, 0, 0));
    for s in &walk.steps {
        if s.jump.is_some() {
            (c.2, focus) = (c.2 + 1, s.focus);
            continue;
        }
        match (press(&model, &am, &dirs, walk.page, focus, s.vk), s.focus) {
            (Outcome::Moved(t), f) if t == f => c.0 += 1,
            (Outcome::Stayed, f) if f == focus => c.0 += 1,
            (Outcome::Moved(_) | Outcome::Stayed, _) => c.1 += 1,
            _ => c.2 += 1,
        }
        focus = s.focus;
    }
    c
}

#[test]
fn lg_fixture_graph_is_the_decoded_page_one() {
    let model = parse_graph(LG_GRAPH).unwrap();
    assert_eq!(model.pages.len(), 1);
    assert_eq!(model.pages[0].windows.len(), 396);
    let g = stats(&model.pages[0]);
    assert_eq!((g.nodes, g.edges, g.clamps), (108, [108, 108, 29, 29], [0, 0, 79, 79]), "same counts");
    assert!(check(&model).clean() || check(&model).bad_windows == 0);
    // the four key words of the focus windows: ok 679, up 680, down 681, back 682
    for w in [16u16, 19, 22, 25] {
        let keys: Vec<(u8, u16)> = model.keys_of(1, w).unwrap().iter().map(|e| (e.vk, e.action)).collect();
        assert_eq!(keys, [(36, 679), (14, 680), (18, 681), (17, 682)], "window {w}");
    }
}

#[test]
fn lg_walk_replays_with_every_step_predicted_from_the_navigation_arrays() {
    let walk = parse_event_walk(LG_WALK).unwrap();
    assert_eq!((walk.page, walk.open, walk.steps.len()), (1, 16, 128));
    assert_eq!(walk.steps.iter().filter(|s| s.jump.is_some()).count(), 19);
    assert_eq!(lg_counts(), (109, 0, 19), "match, mismatch, assisted (the 19 are the SetFocus jumps)");
    // the replay of (starts with no focus) agrees apart from the first step, which it must take as given
    let model = parse_graph(LG_GRAPH).unwrap();
    let steps: Vec<Step> = walk
        .steps
        .iter()
        .map(|s| Step {
            key: ["jump", "", "", "up", "down", "left", "right"][s.event as usize],
            vk: s.vk,
            focus: s.focus,
            page: 1,
        })
        .collect();
    let r = replay(&model, &ActionModel::dell_prior(), &DirVks::dell(), 1, &steps);
    assert_eq!(r.counts(), (109, 0, 19), "{:?}", r.steps[0]);
    assert!(matches!(r.steps[0].1, Verdict::Assisted(Outcome::NoWindow)));
}

#[test]
fn lg_dispatcher_events_read_the_navigation_slot_with_the_same_number() {
    let model = parse_graph(LG_GRAPH).unwrap();
    let walk = parse_event_walk(LG_WALK).unwrap();
    let (mut focus, mut moved, mut clamped, mut jumps) = (walk.open, 0, 0, 0);
    let mut seen = BTreeSet::from([focus]);
    for s in &walk.steps {
        if s.jump.is_some() {
            (focus, jumps) = (s.focus, jumps + 1);
            seen.insert(focus);
            continue;
        }
        if s.focus == focus {
            clamped += 1;
        } else {
            moved += 1;
            let slots = explaining_slots(&model, 1, focus, s.focus);
            assert!(slots.contains(&((s.event - 3) as u8)), "{focus} -> {} by event {}: {slots:?}", s.focus, s.event);
        }
        seen.insert(s.focus);
        focus = s.focus;
    }
    assert_eq!((moved, clamped, jumps), (MOVED, CLAMPED, 19));
    assert_eq!(seen.len(), DISTINCT, "distinct focus ids");
    assert!(walk.steps.iter().any(|s| s.event == 5 || s.event == 6), "a horizontal event is in the walk");
    assert!(seen.iter().all(|f| listed(&model, 1, *f)));
}

fn sam_tallies(graph: &str, walk: &TapWalk) -> [usize; 4] {
    let model = parse_graph(graph).unwrap();
    let mut t = [0usize; 4];
    let mut before = walk.start;
    for tap in &walk.taps {
        let after = (tap.mode, tap.focus);
        assert!(listed(&model, after.0, after.1), "focus {} on page {} is not a decoder window", after.1, after.0);
        let c = classify(&model, before, after);
        t[match c {
            TapClass::Unchanged => 0,
            TapClass::PageChange => 1,
            TapClass::PeerMove => 2,
            TapClass::Unexplained => 3,
        }] += 1;
        before = after;
    }
    t
}

#[test]
fn samsung_walks_are_explained_by_the_decoder_and_identical_on_both_builds() {
    let mut tallies = vec![];
    for (build, graph, walk) in SAM {
        let w = parse_tap_walk(walk).unwrap();
        assert_eq!((w.hold, w.gap, w.first, w.start, w.taps.len()), (1500, 4000, 3000, (1, 0xffff), 14), "{build}");
        let model = parse_graph(graph).unwrap();
        assert_eq!(model.pages.len(), 32, "{build}: pages 27, 28 and 32 are stored, the rest are empty");
        // the pages the walk stands on, by mode value
        let visited: BTreeSet<usize> = w.taps.iter().map(|t| t.mode).collect();
        assert_eq!(visited, BTreeSet::from([27, 28, 32]));
        // up and down keys of the focused windows on the list page: actions 685 and 686, left 687, right 699, ok 697
        for win in [15u16, 19] {
            let a: Vec<Option<u16>> = [14u8, 18, 19, 21, 36].iter().map(|vk| action_of(&model, 27, win, *vk)).collect();
            assert_eq!(a, [Some(685), Some(686), Some(687), Some(699), Some(697)], "{build} window {win}");
            assert_eq!(
                model.pages[26].nav[usize::from(win)],
                None,
                "{build}: no navigation array, the executor moves it"
            );
        }
        tallies.push(sam_tallies(graph, &w));
    }
    // unchanged, page changes, peer moves, unexplained: 3 gaps + 2 ignored taps; 3 page changes; 6 toggles; none
    assert_eq!(tallies, [[5, 3, 6, 0], [5, 3, 6, 0]]);
    assert_eq!(SAM[0].1.lines().skip(1).collect::<Vec<_>>(), SAM[1].1.lines().skip(1).collect::<Vec<_>>());
}

#[test]
fn samsung_replay_through_the_kmap_walk_is_all_assisted() {
    // The decoder has no navigation arrays on these pages: every move is an executor action (685 and 686 here), so the
    // Replay reports every vertical step as assisted, never a mismatch.
    let (_, graph, walk) = SAM[0];
    let model = parse_graph(graph).unwrap();
    let w = parse_tap_walk(walk).unwrap();
    let (am, dirs) = (ActionModel::dell_prior(), DirVks::dell());
    let mut before = w.start;
    let (mut assisted, mut other) = (0, 0);
    for tap in w.taps.iter().filter(|t| t.mode == 27 && t.code != "0f") {
        // the first key after the page opens is the last one that stayed on page 27
        let vk = if tap.code == "04" { 18 } else { 14 };
        if before.0 == 27 && tap.mode == 27 {
            match press(&model, &am, &dirs, 27, before.1, vk) {
                Outcome::Unresolved(a) => {
                    assert!([685, 686].contains(&a));
                    assisted += 1;
                }
                _ => other += 1,
            }
        }
        before = (tap.mode, tap.focus);
    }
    assert_eq!((assisted, other), (5, 0));
    assert_eq!(NO_WINDOW, 0xffff);
}

#[test]
fn sidecar_rows_are_graded_latches_outside_the_protected_register_spans() {
    let text = include_str!("../../../data/boards/registers/lg-28mq780.focus.registers.json");
    // AP-side spans of the PM refusal list (0x103300.., 0x100e80, 0x100544, 0x10054c, HDMI/DP banks 0x1702xx, 0x1730xx)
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
    assert!(rows >= 10, "{rows}");
}

#[test]
fn stored_walk_parsers_reject_what_they_cannot_read() {
    assert!(parse_graph("w 1 2 3 4 5 | 36:1\n").is_err(), "a window before its page");
    assert!(parse_graph("page 1 windows 2\nw 5 1 1 1 1 |\n").is_err(), "an id past the window count");
    assert!(parse_graph("page 1 windows 2\nw 1 1 1 1 | 36-1\n").is_err(), "a key word without a colon");
    assert!(parse_event_walk("step 3 14\n").is_err());
    assert!(parse_tap_walk("tap 0f 27\n").is_err());
    let g = parse_graph("page 2 windows 3\nw 1 - - - - | 14:5\n").unwrap();
    assert_eq!((g.pages.len(), g.keys_of(2, 1).map(<[_]>::len)), (2, Some(1)));
}

#[test]
#[ignore = "boots the LG 3.03 image and calls its page-event dispatcher"]
fn lg_live_dispatcher_walk_equals_the_fixture() {
    let Some(image) = live::library("lg-28mq780", "lg-28mq780_3.03") else { return };
    let walk = parse_event_walk(LG_WALK).unwrap();
    let steps: Vec<(u32, Option<u16>)> = walk.steps.iter().map(|s| (s.event, s.jump)).collect();
    let Some((open, focus)) = live::lg_dispatch(&image, walk.page as u32, &steps) else { return };
    assert_eq!(open, walk.open);
    let want: Vec<u16> = walk.steps.iter().map(|s| s.focus).collect();
    assert_eq!(focus, want, "the live focus ids equal the stored walk");
}

#[test]
#[ignore = "boots the LG 3.03 image twice"]
fn lg_real_key_ids_never_move_the_focus_and_without_the_poke_no_window_opens() {
    let Some(image) = live::library("lg-28mq780", "lg-28mq780_3.03") else { return };
    let ids = [8u8, 1, 4, 6, 7, 0x40, 0x41, 0x44, 0x48];
    let Some(poked) = live::lg_keys(&image, &ids, Some(1)) else { return };
    assert!(poked.iter().all(|f| *f == 16), "page 1 open, keys reach the TV-style key switch only: {poked:?}");
    let plain = live::lg_keys(&image, &ids[..3], None).unwrap();
    assert!(plain.iter().all(|f| *f == 0xffff), "no poke: no window system open: {plain:?}");
}

#[test]
#[ignore = "boots both Samsung G5 builds"]
fn samsung_live_walks_equal_the_fixtures_and_the_menu_flag_never_moves() {
    for (build, _, walk) in SAM {
        let Some(image) = live::library("samsung-odyssey-g5-lc34g55t", build) else { return };
        let w = parse_tap_walk(walk).unwrap();
        let (mode, focus, flag) =
            if build == "1005.3" { (0x4c_ebe4, 0x44_be7c, Some(0x4c_ea6b)) } else { (0x4d_1f44, 0x44_f194, None) };
        let (start, seen) = live::samsung(&image, mode, focus, &w, flag);
        assert_eq!(start, (w.start.0 as u32, u32::from(w.start.1)), "{build}");
        let want: Vec<(u32, u32)> = w.taps.iter().map(|t| (t.mode as u32, u32::from(t.focus))).collect();
        assert_eq!(seen.iter().map(|s| (s.0, s.1)).collect::<Vec<_>>(), want, "{build}");
        assert!(seen.iter().all(|s| s.2 == 0), "{build}: menu flag 0x4cea6b stays 0 in every mode of the walk");
    }
}
