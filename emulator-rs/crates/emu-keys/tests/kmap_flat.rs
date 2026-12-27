//! Default-tier tests: the flat UI-state graph decoder on synthetic data (no firmware).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::keymap::anchors::JumpTable;
use emu_keys::keymap::flat_edges::{Outcome, Tgt, Verdict, predict, replay};
use emu_keys::keymap::flat_graph::{FlatGraph, LAYOUTS, Row, StateRec, StateTable, find_state_table};
use emu_keys::keymap::flat_json::{Evidence, to_json};
use emu_keys::keymap::flat_ops::{Bin, Op, Program, Rel, Rhs, Test};
use emu_keys::keymap::flat_paths::{Cfg, Effect, Guard, Label, Target, Val, explore};
use emu_keys::keymap::flat_walk::{Score, Seen, check};
use emu_keys::keymap::image::AppImage;
use std::collections::BTreeMap;

const BASE: u32 = 0x1000;
const STATE: u32 = 0x44_18a4;
const HEAD: u32 = 0x80;

fn put32(m: &mut [u8], at: u32, v: u32) {
    let o = (at - BASE) as usize;
    m[o..o + 4].copy_from_slice(&v.to_le_bytes());
}

/// 14 state records at 0x1100, rows at 0x1400 with the given layout, key arrays at 0x1c00 (7 words each).
fn records(layout: usize) -> Vec<u8> {
    let l = LAYOUTS[layout];
    let mut m = vec![0u8; 0x1000];
    for s in 0..14u32 {
        let rec = BASE + 0x100 + 0x1c * s;
        let rows = BASE + 0x400 + 0x40 * s;
        put32(&mut m, rec + 8, rows);
        put32(&mut m, rec + 12, 2);
        for r in 0..2u32 {
            let row = rows + l.stride * r;
            m[(row + l.link - BASE) as usize] = if r == 0 { 0x1c } else { 6 };
            let keys = BASE + 0xc00 + 0x1c * (s * 2 + r);
            put32(&mut m, row + l.keys, keys);
            for k in 0..7 {
                put32(&mut m, keys + 4 * k, if k == 2 { 26 } else { 0 });
            }
        }
    }
    m
}

#[test]
fn the_state_table_is_found_under_each_row_layout() {
    for (i, l) in LAYOUTS.iter().enumerate() {
        let m = records(i);
        let t = find_state_table(&AppImage::new(&m, BASE)).unwrap();
        assert_eq!((t.layout, t.base, t.recs.len()), (*l, BASE + 0x100, 14), "layout {i}");
        let r = &t.recs[3];
        assert_eq!((r.state, r.rows.len(), r.rows[0].link, r.rows[1].link), (3, 2, 0x1c, 6));
        assert_eq!(r.rows[0].keys.unwrap()[2], 26);
    }
    assert!(find_state_table(&AppImage::new(&[0u8; 0x400], BASE)).is_err());
}

fn op(pc: u32, o: Op) -> (u32, Op, u8) {
    (pc, o, 4)
}

#[allow(clippy::unnecessary_wraps)]
fn test(ra: u8, rel: Rel, v: i64) -> Option<Test> {
    Some(Test { ra, rel, rhs: Rhs::Imm(v) })
}

/// r14 = state base; r8 = settings byte 0x98; `if r8 == 4 { state = 0x1b } else { state = 0x20 }`, then back to the head.
fn handler() -> Program {
    Program::from_ops(vec![
        op(0x100, Op::Set(14, 0x44_0000)),
        op(0x104, Op::Set(6, 0x39_0000)),
        op(0x108, Op::Load { rd: 7, off: 0x6814, ra: 6, width: 4 }),
        op(0x10c, Op::Load { rd: 8, off: 0x98, ra: 7, width: 1 }),
        op(0x110, Op::Branch { test: test(8, Rel::Eq, 4), negate: false, target: 0x140 }),
        op(0x114, Op::Set(9, 0x20)),
        op(0x118, Op::Store { rv: 9, off: 0x18a4, ra: 14 }),
        op(0x11c, Op::Jump(HEAD)),
        op(0x140, Op::Set(9, 0x1b)),
        op(0x144, Op::Store { rv: 9, off: 0x18a4, ra: 14 }),
        op(0x148, Op::Set(10, 0)),
        op(0x14c, Op::Store { rv: 10, off: 0x18a5, ra: 14 }),
        op(0x150, Op::Jump(HEAD)),
    ])
}

fn cfg(known: Option<(u8, u8)>, writers: &[u32]) -> Cfg<'_> {
    Cfg { state: STATE, focus: STATE + 1, head: HEAD, known, rom: None, writers }
}

fn goto(p: &emu_keys::keymap::flat_types::Path) -> (u8, bool) {
    match &p.effect {
        Effect::Goto { state: Target::Const(c), focus, .. } => (*c, focus == &Some(Target::Const(0))),
        e => panic!("not a goto: {e:?}"),
    }
}

#[test]
fn a_branch_on_a_settings_byte_gives_two_paths_with_named_guards() {
    let mut paths = explore(&handler(), &cfg(None, &[]), 0x100, &vec![Val::Unk; 32]);
    paths.sort_by_key(|p| goto(p).0);
    assert_eq!(paths.len(), 2);
    assert_eq!((goto(&paths[0]), goto(&paths[1])), ((0x1b, true), (0x20, false)));
    let g = &paths[0].guards[0];
    assert_eq!(g.label, Label::Field { ptr: 0x39_6814, off: 0x98 });
    assert_eq!(g.to_string(), "[0x396814]+0x98 == 0x4");
    assert!(g.eval(4) && !g.eval(5));
    assert_eq!(paths[1].guards[0].to_string(), "[0x396814]+0x98 != 0x4");
}

#[test]
fn a_known_state_decides_a_state_guard_and_contradictory_guards_are_pruned() {
    let p = Program::from_ops(vec![
        op(0x100, Op::Set(14, 0x44_0000)),
        op(0x104, Op::Load { rd: 5, off: 0x18a4, ra: 14, width: 1 }),
        op(0x108, Op::Branch { test: test(5, Rel::Eq, 0x18), negate: false, target: 0x120 }),
        op(0x10c, Op::Jump(HEAD)),
        op(0x120, Op::Branch { test: test(5, Rel::Eq, 0x19), negate: false, target: 0x130 }),
        op(0x124, Op::Return),
        op(0x130, Op::Return),
    ]);
    let open = explore(&p, &cfg(None, &[]), 0x100, &vec![Val::Unk; 32]);
    // state == 0x18 then state == 0x19 contradicts: three paths become two plus the 0x18 fall-through
    assert_eq!(open.len(), 2, "{open:?}");
    let known = explore(&p, &cfg(Some((0x18, 0)), &[]), 0x100, &vec![Val::Unk; 32]);
    assert_eq!(known.len(), 1);
    assert!(known[0].guards.is_empty());
}

#[test]
fn a_call_to_a_state_writer_marks_the_path_via_and_calls_otherwise_do_not() {
    let p = Program::from_ops(vec![op(0x100, Op::Call(Some(0x900))), op(0x104, Op::Return)]);
    let via = explore(&p, &cfg(None, &[0x900]), 0x100, &vec![Val::Unk; 32]);
    assert_eq!(via[0].effect, Effect::Via(0x900));
    let plain = explore(&p, &cfg(None, &[]), 0x100, &vec![Val::Unk; 32]);
    assert_eq!(plain[0].effect, Effect::NoChange);
}

#[test]
fn constant_arithmetic_and_table_reads_fold_when_a_rom_range_is_given() {
    let mut data = vec![0u8; 0x100];
    put32(&mut data, BASE + 0x40, 0x1b);
    let img = AppImage::new(&data, BASE);
    // r3 = 0x1000 + 4 * 16 (a table word in the rom range) ; state = r3 low byte
    let p = Program::from_ops(vec![
        op(0x100, Op::Set(14, 0x44_0000)),
        op(0x104, Op::Set(3, i64::from(BASE))),
        op(0x108, Op::Set(4, 16)),
        op(0x10c, Op::Bin(Bin::Shl, 4, 4, Rhs::Imm(2))),
        op(0x110, Op::Bin(Bin::Add, 3, 3, Rhs::Reg(4))),
        op(0x114, Op::Load { rd: 5, off: 0, ra: 3, width: 4 }),
        op(0x118, Op::Store { rv: 5, off: 0x18a4, ra: 14 }),
        op(0x11c, Op::Return),
    ]);
    let c = Cfg { rom: Some((img, (BASE, BASE + 0x100))), ..cfg(None, &[]) };
    let paths = explore(&p, &c, 0x100, &vec![Val::Unk; 32]);
    assert_eq!(goto_state(&paths[0]), 0x1b);
}

fn goto_state(p: &emu_keys::keymap::flat_types::Path) -> u8 {
    goto(p).0
}

fn out(target: Tgt, open: Vec<Guard>) -> Outcome {
    Outcome { target, open, focus: None }
}

fn guard(off: i64, val: i64) -> Guard {
    Guard { label: Label::Field { ptr: 0x39_6814, off }, add: 0, rel: Rel::Eq, val, holds: true }
}

/// State 6 key 0 -> event 46 (setting 0x98 picks 0x1b or 0x24), key 1 -> event 26 (always 0x18), key 2 -> event 7 (the
/// state of that number), key 3 -> event 9 (the focused row's link), key 4 -> event 50 (nothing). State 0x18 row 1 key 0
/// -> event 46 with an unresolved call result.
fn graph() -> FlatGraph {
    let row = |keys: [u32; 7], link| Row { addr: 0, link, keys_ptr: 1, keys: Some(keys) };
    let rec = |state, rows| StateRec { state, enter: 0, leave: 0, flags: 0, rows };
    let mut recs: Vec<StateRec> = (0..0x19).map(|s| rec(s, vec![row([0; 7], 6)])).collect();
    recs[6] = rec(6, vec![row([46, 0, 26, 7, 50, 0, 0], 0x1c)]);
    recs[0x18] = rec(0x18, vec![row([0; 7], 6), row([46, 0, 0, 0, 0, 0, 0], 6)]);
    let mut cells = BTreeMap::new();
    cells.insert(
        (6, 0, 46),
        vec![out(Tgt::Goto(0x1b), vec![guard(0x98, 4)]), out(Tgt::Goto(0x24), vec![guard(0x98, 0)])],
    );
    cells.insert((6, 0, 26), vec![out(Tgt::Goto(0x18), vec![])]);
    cells.insert((6, 0, 7), vec![out(Tgt::Event, vec![])]);
    cells.insert((6, 0, 50), vec![out(Tgt::Stay, vec![])]);
    cells.insert((0x18, 1, 46), vec![out(Tgt::Unknown("via 9ff".into()), vec![])]);
    FlatGraph {
        table: StateTable { layout: LAYOUTS[0], base: 0, recs },
        state: STATE,
        focus: STATE + 1,
        jt: JumpTable { site: 0, base: 0, count: 51 },
        head: HEAD,
        handlers: BTreeMap::new(),
        cells,
    }
}

fn assume(v: Option<i64>) -> BTreeMap<String, i64> {
    v.map(|v| ("[0x396814]+0x98".to_owned(), v)).into_iter().collect()
}

#[test]
fn predictions_resolve_with_assumptions_and_stay_open_without_them() {
    let g = graph();
    assert_eq!(predict(&g, 6, 0, 46, &assume(Some(4))), (Verdict::Predicted, (0x1b, 0)));
    assert_eq!(predict(&g, 6, 0, 46, &assume(Some(0))), (Verdict::Predicted, (0x24, 0)));
    assert_eq!(predict(&g, 6, 0, 46, &assume(None)).0, Verdict::Ambiguous(vec![0x1b, 0x24]));
    assert_eq!(predict(&g, 6, 0, 46, &assume(Some(9))).0, Verdict::NoEffect);
    assert_eq!(predict(&g, 6, 0, 7, &assume(None)), (Verdict::Predicted, (7, 0)));
    assert_eq!(predict(&g, 6, 0, 50, &assume(None)).0, Verdict::NoEffect);
    assert_eq!(predict(&g, 0x18, 1, 46, &assume(None)).0, Verdict::Assisted("via 9ff".into()));
    let steps = replay(&g, (6, 0), &[2, 1, 4], &assume(None));
    assert_eq!((steps[0].after.0, steps[0].verdict.clone()), (0x18, Verdict::Predicted));
    assert_eq!(steps[1].event, None, "no event on key 1 of state 0x18 row 0");
    assert_eq!(steps[2].verdict, Verdict::NoEffect);
}

#[test]
fn walk_steps_are_scored_from_the_observed_state() {
    let g = graph();
    let walk = [
        Seen { key: 0, state: 0x1b, focus: 0 },
        Seen { key: 2, state: 0x19, focus: 0 },
        Seen { key: 3, state: 6, focus: 0 },
        Seen { key: 4, state: 6, focus: 0 },
    ];
    let (s, notes) = check(&g, (6, 0), &walk, &assume(Some(4)));
    assert_eq!(s.exact, 1);
    assert_eq!(s.total(), 4, "{s:?} {notes:?}");
    let (s, _) = check(&g, (6, 0), &walk[..1], &assume(None));
    assert_eq!((s.ambiguous_hit, s.exact), (1, 0));
    assert_eq!(Score::default().total(), 0);
}

#[test]
fn the_json_table_lists_each_readable_key_edge_with_its_grade() {
    let mut ev = Evidence { board: "synthetic".into(), assume: assume(Some(4)), ..Evidence::default() };
    ev.observed.insert((6, 0, 26), (0x18, 0));
    ev.pressed.insert((6, 0, 2));
    ev.autonomous.push((0x2000, Some(6)));
    let j = to_json(&graph(), &ev);
    assert!(j.contains("\"schema\":\"emu.flat_graph/1\"") && j.contains("\"board\":\"synthetic\""));
    assert!(j.contains(
        "{\"s\":6,\"r\":0,\"k\":2,\"e\":26,\"to\":24,\"focus\":0,\"g\":\"C\",\"static\":\"exact\",\"pressed\":true}"
    ));
    assert!(
        j.contains("\"k\":0,\"e\":46,\"to\":27,\"focus\":0,\"g\":\"I\""),
        "static single prediction is grade I: {j}"
    );
    assert!(j.contains("\"site\":\"0x2000\",\"value\":6"));
    assert_eq!(j.matches("\"s\":").count(), 5, "four edges in state 6 and one in state 0x18 row 1");
}

#[test]
fn real_instruction_encodings_reduce_to_the_ops_the_walker_uses() {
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
    let p = Program::from_image(&AppImage::new(&code, 0x29_7d3a));
    let ops: Vec<Op> = p.range(0x29_7d3a, 0x29_7d3a + 32).iter().map(|e| e.1).collect();
    assert_eq!(
        ops,
        [
            Op::Set(7, 0x30),
            Op::Bin(Bin::Mul, 7, 3, Rhs::Reg(7)),
            Op::Set(6, 0x3f_0000),
            Op::Add(6, 6, -0x44),
            Op::Bin(Bin::Add, 7, 7, Rhs::Reg(6)),
            Op::Load { rd: 3, off: 4, ra: 7, width: 4 },
        ]
    );
    assert_eq!(p.function_start(0x29_7d3a + 8), None);
}
