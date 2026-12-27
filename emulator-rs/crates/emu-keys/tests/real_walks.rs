//! Real key walks of the KTC M27P20P and Cooler Master GP27U (button events through the board's key path, no poke).
//! Fixtures under `tests/real/` (ids and numbers only) are checked offline against the edge tables and the committed
//! `*.flat_graph.real.json` (default tier); the same walks go live on the emulator open loop (ignored tier, skipped without
//! the images).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::keymap::real::{Counts, Walks, annotate, parse};
use std::collections::{BTreeMap, BTreeSet};

const KTC_WALK: &str = include_str!("real/ktc-m27p20p.walk");
const GP_WALK: &str = include_str!("real/cooler-master-gp27u.walk");
const KTC_NOPLUG: &str = include_str!("real/ktc-m27p20p.noplug.walk");
const GP_NOPLUG: &str = include_str!("real/cooler-master-gp27u.noplug.walk");
const KTC_TABLE: &str = include_str!("../../../data/keymap/ktc-m27p20p.flat_graph.json");
const GP_TABLE: &str = include_str!("../../../data/keymap/cooler-master-gp27u.flat_graph.json");
const KTC_REAL: &str = include_str!("../../../data/keymap/ktc-m27p20p.flat_graph.real.json");
const GP_REAL: &str = include_str!("../../../data/keymap/cooler-master-gp27u.flat_graph.real.json");
const KTC_SIDE: &str = include_str!("../../../data/boards/registers/ktc-m27p20p.real_keys.registers.json");
const GP_SIDE: &str = include_str!("../../../data/boards/registers/cooler-master-gp27u.real_keys.registers.json");
const SPANS: &str = include_str!("../../../data/boards/refused_spans.json");

fn both() -> [(&'static str, Walks); 2] {
    [("ktc", parse(KTC_WALK).unwrap()), ("gp27u", parse(GP_WALK).unwrap())]
}

fn edge(w: &Walks, node: u32, key: u8) -> (u8, u8) {
    let e = w.edges.iter().find(|e| e.node == node && e.key == key).unwrap();
    (e.to_state, e.to_focus)
}

#[test]
fn fixtures_are_one_tree_with_rising_ticks() {
    for (b, w) in both() {
        assert!(w.nodes.len() > 40 && w.edges.len() > 200, "{b}: {} nodes {} edges", w.nodes.len(), w.edges.len());
        assert_eq!((w.nodes[0].parent, w.nodes[0].state, w.nodes[0].focus), (-1, 6, 0), "{b}: the walk starts in idle");
        let by: BTreeMap<u32, _> = w.nodes.iter().map(|n| (n.id, n)).collect();
        assert_eq!(by.len(), w.nodes.len(), "{b}: ids are unique");
        for n in w.nodes.iter().skip(1) {
            let p = by[&(n.parent as u32)];
            assert!(n.press >= p.check && n.release > n.press && n.check >= n.release, "{b}: node {} ticks", n.id);
        }
        for e in &w.edges {
            assert!(by.contains_key(&e.node) && e.press >= by[&e.node].check, "{b}: edge of node {}", e.node);
            assert!(e.key <= 4 && e.release >= e.press && e.check >= e.release, "{b}: edge ticks");
        }
    }
}

#[test]
fn schedules_are_plain_open_loop_press_release_pairs() {
    for (b, w) in both() {
        for n in &w.nodes {
            let s = w.schedule(n.id);
            assert_eq!(s[0], (0, "source_plug_dp1".to_owned()), "{b}");
            let depth = {
                let (mut d, mut cur) = (0, n);
                while cur.parent >= 0 {
                    d += usize::from(cur.key.is_some());
                    cur = w.nodes.iter().find(|x| x.id == cur.parent as u32).unwrap();
                }
                d
            };
            assert_eq!(s.len(), 1 + 2 * depth, "{b}: node {}", n.id);
            assert!(s.windows(2).all(|p| p[0].0 <= p[1].0), "{b}: sorted");
            for pair in s[1..].chunks(2) {
                assert!(pair[0].1.starts_with("key_press_") && pair[1].1 == "key_release_all", "{b}");
            }
            if depth > 0 {
                assert_eq!(s.last().unwrap().0, n.release, "{b}: node {} ends with its own release", n.id);
            }
        }
        for e in w.edges.iter().take(50) {
            let s = w.edge_schedule(e);
            assert_eq!(s[s.len() - 2].0, e.press, "{b}");
            assert_eq!(s[s.len() - 1].0, e.release, "{b}");
        }
        let json = Walks::events_json(&w.schedule(w.nodes.len() as u32 - 1));
        assert!(json.starts_with("{\"schema\":\"emu.events/1\"") && json.contains("source_plug_dp1"), "{b}");
    }
}

#[test]
fn without_a_source_keys_do_nothing_in_the_no_signal_state_and_the_ktc_exit_key_still_opens_a_menu() {
    for (b, text) in [("ktc", KTC_NOPLUG), ("gp27u", GP_NOPLUG)] {
        let w = parse(text).unwrap();
        assert!(!w.plug && w.schedule(0).is_empty(), "{b}: no plug event");
        // a node reached by waiting has no key and no events of its own
        let waited: Vec<_> = w.nodes.iter().filter(|n| n.parent >= 0 && n.key.is_none()).collect();
        assert!(waited.iter().any(|n| n.state == 0x80), "{b}: the no-signal state arrives by itself");
        let ignored = w.edges.iter().filter(|e| e.state == 0x80 && e.key < 4).count();
        assert_eq!(ignored, 4, "{b}: four keys, state 0x80 never leaves");
        assert!(w.edges.iter().filter(|e| e.state == 0x80).all(|e| e.to_state == 0x80), "{b}");
    }
    let ktc = parse(KTC_NOPLUG).unwrap();
    // exit key at idle without a source opens the 0x18 menu on focus 3 (with a source: focus 0); the menu times out to 2
    assert_eq!(edge(&ktc, 0, 2), (0x18, 3));
    assert!(ktc.nodes.iter().any(|n| n.key.is_none() && (n.state, n.focus) == (2, 0)));
    // Says state 4 key 3 goes to 8 (event 4, assisted); the press goes to 2
    assert!(ktc.edges.iter().any(|e| (e.state, e.key, e.to_state) == (4, 3, 2) && !e.raced));
}

#[test]
fn idle_keys_reach_the_known_popups_and_the_power_key_goes_to_state_zero() {
    let [(_, ktc), (_, gp)] = both();
    // Also reached by a held key; here with button taps released as soon as the scan accepts them
    for (key, to) in [(0, 0x1b), (1, 0x1c), (2, 0x18), (3, 0x24), (4, 0)] {
        assert_eq!(edge(&ktc, 0, key), (to, 0), "ktc key {key}");
    }
    for (key, to) in [(0, 0x28), (1, 0x1b), (2, 0x16), (3, 0x1a), (4, 0)] {
        assert_eq!(edge(&gp, 0, key), (to, 0), "gp27u key {key}");
    }
}

#[test]
fn menus_move_focus_back_to_idle_and_open_the_page_engine() {
    let [(_, ktc), (_, gp)] = both();
    // (board walk, menu states, rows per state, focus the page engine opens on)
    for (w, menus, open) in [(&ktc, &[(0x1b, 4), (0x1c, 3), (0x18, 4)][..], 35), (&gp, &[(0x16, 5)][..], 41)] {
        for &(st, rows) in menus {
            let es: Vec<_> = w.edges.iter().filter(|e| e.state == st && !e.raced).collect();
            assert!(es.len() >= rows, "state {st:#x}");
            for e in es {
                let f = e.focus;
                let want = match e.key {
                    0 => (0x81, open),
                    1 => (6, 0),
                    2 => (st, (f + rows as u8 - 1) % rows as u8),
                    3 => (st, (f + 1) % rows as u8),
                    _ => (0, 0),
                };
                assert_eq!((e.to_state, e.to_focus), want, "state {st:#x} focus {f} key {}", e.key);
            }
        }
    }
}

#[test]
fn the_page_engine_follows_one_row_rule_on_both_boards() {
    let [(_, ktc), (_, gp)] = both();
    // heading rows (even) move by two with keys 2 and 3, every row steps to the next with key 0, key 1 and item-row keys
    // 2 and 3 change neither state nor focus; the last two rows leave through key 0 to idle
    for (w, rows) in [(&ktc, 36u8), (&gp, 42u8)] {
        let at: BTreeMap<(u8, u8), (u8, u8)> =
            w.edges.iter().filter(|e| e.state == 0x81).map(|e| ((e.focus, e.key), (e.to_state, e.to_focus))).collect();
        for f in 0..rows {
            let last = f >= rows - 2;
            assert_eq!(at[&(f, 0)], if last { (6, 0) } else { (0x81, f + 1) }, "row {f} key 0");
            assert_eq!(at[&(f, 1)], (0x81, f), "row {f} key 1");
            if f == rows - 1 {
                assert_eq!((at[&(f, 2)], at[&(f, 3)]), ((0x81, f - 1), (0x81, 0)), "last row");
            } else if f % 2 == 0 {
                assert_eq!(at[&(f, 2)], (0x81, if f == 0 { rows - 1 } else { f - 2 }), "row {f} key 2");
                assert_eq!(at[&(f, 3)], (0x81, f + 2 - u8::from(f == rows - 2)), "row {f} key 3");
            } else {
                assert_eq!((at[&(f, 2)], at[&(f, 3)]), ((0x81, f), (0x81, f)), "item row {f}");
            }
        }
    }
}

fn counts(w: &[&Walks], table: &str, real: &str) -> Counts {
    let (text, c) = annotate(table, w);
    assert_eq!(text, real, "the committed real table is the annotation of the fixture");
    c
}

#[test]
fn the_real_edge_tables_are_the_annotation_of_the_fixtures() {
    let [(_, ktc), (_, gp)] = both();
    let k = counts(&[&ktc, &parse(KTC_NOPLUG).unwrap()], KTC_TABLE, KTC_REAL);
    let g = counts(&[&gp, &parse(GP_NOPLUG).unwrap()], GP_TABLE, GP_REAL);
    // coverage of the changing edges (289 KTC, 319 GP27U): confirmed, contradicted, static only
    assert_eq!((k.changing, k.changing_confirmed, k.changing_contradicted, k.changing_static), (289, 12, 10, 267));
    assert_eq!((g.changing, g.changing_confirmed, g.changing_contradicted, g.changing_static), (319, 5, 6, 308));
    assert_eq!((k.other_confirmed, k.other_contradicted, k.outside), (26, 19, 152));
    assert_eq!((g.other_confirmed, g.other_contradicted, g.outside), (10, 9, 172));
    // the original files are untouched in shape: the real files add fields to the same edge lines
    for (t, r) in [(KTC_TABLE, KTC_REAL), (GP_TABLE, GP_REAL)] {
        assert_eq!(t.matches("\"static\":").count(), r.matches("\"real_verdict\":").count());
        assert!(r.contains("\"real_counts\":") && r.contains("\"real_outside_table\":["));
        assert!(r.matches("\"real\":true").count() > 0);
    }
}

#[test]
fn contradictions_are_the_press_going_elsewhere_than_the_dispatcher_oracle() {
    let mut seen: BTreeMap<&str, BTreeSet<(i64, i64)>> = BTreeMap::new();
    for (b, real) in [("ktc", KTC_REAL), ("gp27u", GP_REAL)] {
        for l in real.lines().filter(|l| l.contains("\"real_verdict\":\"contradicted\"")) {
            let num = |k: &str| {
                let p = l.find(&format!("\"{k}\":")).unwrap() + k.len() + 3;
                l[p..].split([',', '}']).next().unwrap().parse::<i64>().unwrap()
            };
            seen.entry(b).or_default().insert((num("s"), num("k")));
        }
    }
    // keys 0 (enter), 1 (back) and the power key 4 in the menu states, state 0x24 only the power key, and key 3 in the
    // no-signal state 4 (without a source)
    assert!(seen["ktc"].iter().all(|(s, k)| [0x18, 0x1b, 0x1c, 0x24, 4].contains(s) && [0, 1, 3, 4].contains(k)));
    assert!(
        seen["ktc"].contains(&(0x1c, 0))
            && seen["ktc"].contains(&(0x1c, 4))
            && seen["ktc"].contains(&(0x24, 4))
            && seen["ktc"].contains(&(4, 3))
    );
    assert!(seen["gp27u"].iter().all(|(s, k)| *s == 0x16 && [0, 1, 4].contains(k)));
}

fn sidecar_handles(text: &str) -> Vec<u32> {
    text.lines()
        .filter_map(|l| l.trim().strip_prefix("\"0x"))
        .map(|l| u32::from_str_radix(&l[..l.find('"').unwrap()], 16).unwrap())
        .map(|a| {
            let o = a - 0xa000_0000;
            if o % 2 == 0 { o / 2 } else { o.div_ceil(2) }
        })
        .collect()
}

#[test]
fn the_sidecars_are_six_graded_latch_rows_outside_every_refused_span() {
    let spans: Vec<u32> = SPANS
        .lines()
        .filter_map(|l| l.trim().strip_prefix("\"start\": \"0x").or_else(|| l.trim().strip_prefix("\"end\": \"0x")))
        .map(|l| u32::from_str_radix(&l[..l.find('"').unwrap()], 16).unwrap())
        .collect();
    assert_eq!(spans.len() % 2, 0);
    for (b, text) in [("ktc", KTC_SIDE), ("gp27u", GP_SIDE)] {
        let hs = sidecar_handles(text);
        assert_eq!(hs.len(), 6, "{b}");
        assert!(text.lines().filter(|l| l.contains("\"grade\":\"U\"")).count() == 6, "{b}: every row graded U");
        for h in hs {
            assert!(spans.chunks(2).all(|s| h < s[0] || h >= s[1]), "{b}: handle {h:#x} inside a refused span");
            assert!(matches!(h >> 8, 0x130e | 0x1310), "{b}: bank {:#x}", h >> 8);
        }
    }
}

/// The live tier: the same schedules, open loop, on a fresh boot of each library image.
mod live {
    use super::{GP_WALK, KTC_WALK};
    use emu_keys::keymap::real::{Walks, parse};
    use emu_machine::cache::{self, BootTarget};
    use emu_machine::events::Schedule;
    use emu_machine::{RunEnd, Session, embedded};
    use emu_testkit::repo_file;

    fn replay(walk: &str, dir: &str, fragment: &str, step: usize) {
        let w = parse(walk).unwrap();
        let Some(root) = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}")) else {
            return eprintln!("skipped: no library folder {dir}");
        };
        let mut names: Vec<_> = std::fs::read_dir(root).unwrap().flatten().map(|e| e.path()).collect();
        names.sort();
        let Some(path) = names.into_iter().find(|p| {
            let n = p.file_name().unwrap().to_string_lossy().into_owned();
            n.contains(fragment) && n.contains("update-image") && p.extension().is_some_and(|x| x == "bin")
        }) else {
            return eprintln!("skipped: no image {dir} {fragment}");
        };
        let side =
            repo_file(&format!("emulator-rs/data/boards/registers/{}.real_keys.registers.json", w.board)).unwrap();
        let mut board = embedded(&w.board).unwrap();
        board.registers.extra.push(side.to_string_lossy().into_owned());
        let mut m =
            cache::boot_cached(&emu_core::dump::read(path).unwrap(), &board, &BootTarget::MAIN_LOOP).unwrap().machine;
        let snap = m.snapshot();
        let mut run = |sched: Vec<(u64, String)>, until: u64| {
            m.restore(&snap).unwrap();
            let text = Walks::events_json(&sched);
            m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
            let mut s = Session::attach(&mut m, false).unwrap();
            let mut end = RunEnd::Time;
            while end == RunEnd::Time && u64::from(s.elapsed(&mut m).unwrap()) < until {
                end = s.run(&mut m, 20).unwrap();
            }
            let b = m.read_memory(w.state_addr, 2).unwrap();
            (b[0], b[1])
        };
        for n in w.nodes.iter().step_by(step) {
            assert_eq!(run(w.schedule(n.id), n.check), (n.state, n.focus), "{}: node {}", w.board, n.id);
        }
        for e in w.edges.iter().step_by(step * 2).filter(|e| !e.raced) {
            let what = format!("{}: edge {} key {}", w.board, e.node, e.key);
            assert_eq!(run(w.edge_schedule(e), e.check), (e.to_state, e.to_focus), "{what}");
        }
    }

    #[test]
    #[ignore = "boots the KTC image and replays every fifth node"]
    fn ktc_walk_replays_open_loop() {
        replay(KTC_WALK, "ktc-m27p20p", "M2720-2.0.3A", 5);
    }

    #[test]
    #[ignore = "boots the GP27U image and replays every fifth node"]
    fn gp27u_walk_replays_open_loop() {
        replay(GP_WALK, "cooler-master-gp27u", "1.45", 5);
    }
}
