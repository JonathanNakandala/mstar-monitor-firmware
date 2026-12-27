//! Outputs of the second family's run: the candidate map (the `emu.osd.map/1` fields the existing parser reads, filled with the
//! family's functions, plus a `family` block the parser ignores and that is a schema proposal), the rectangle log (rectangle
//! records only, no resource bytes), an ASCII box picture per key phase, and a text report.

use crate::gopwalk::{Call, GopOutcome};
use crate::mapout::Candidate;
use crate::{Found, Grade};
use serde_json::{Value, json};
use std::collections::BTreeSet;
use std::fmt::Write as _;

fn lift<T: Copy, U>(f: &Found<T>, g: impl Fn(T) -> Option<U>) -> Found<U> {
    match f.value.and_then(g) {
        Some(v) => Found::new(v, f.grade, f.evidence.clone()),
        None => Found::unknown(f.evidence.clone()),
    }
}

/// The fields of `emu.osd.map/1` filled from this family: `draw` is the geometry setter (rectangle register r6 holds left,
/// right, top, bottom: the parser's reading as x, y, w, h is wrong for it, see `family.rect_order`), `show` the focus setter.
#[must_use]
pub fn candidate(o: &GopOutcome) -> Candidate {
    let mut c = Candidate::unknown(&o.board, "the second family's run did not find it");
    c.draw_pc = o.geom.clone();
    c.kind_reg = lift(&o.regs, |r| Some(r[1]));
    c.rect_reg = lift(&o.regs, |r| Some(r[0]));
    c.record_reg = lift(&o.regs, |r| Some(r[2]));
    c.dc_reg = Found::new(4, Grade::I, "unused by the geometry setter (r4 is the item index and stays 0)");
    c.record_bytes =
        Found::new(16, Grade::I, "the hook reads 16 bytes behind the rectangle pointer (no record layout)");
    c.show_pc = o.focus.clone();
    c.hwnd_reg = Found::new(3, Grade::I, "item index of the focus setter (not a window id)");
    c.on_reg = Found::new(5, Grade::I, "state mask word of the focus setter (not a show flag)");
    c.ui_state = o.ui_state.clone();
    c.canvas = o.canvas.clone();
    c
}

fn g(f: &Found<impl Copy>) -> Value {
    json!({ "grade": f.grade.letter(), "evidence": f.evidence })
}

/// The candidate document with the `family` block.
#[must_use]
pub fn map_json(o: &GopOutcome) -> Value {
    let mut v = candidate(o).to_json();
    let hex = |f: &Found<u32>| f.value.map(|x| json!(format!("{x:#x}")));
    v["notes"] = json!(
        "Proposal from emu-osd-discover family gop-windows. The OSD of this family is a set of hardware graphics windows; \
         `draw` is the window geometry setter and its rectangle is (left, right, top, bottom), `show` is the item focus setter. \
         Do not use the draw/show hooks of emu-osd on it as they are (they read x, y, w, h). Not accepted yet."
    );
    v["family"] = json!({
        "name": "gop-windows",
        "rect_order": "ltrb",
        "rect_halfwords": [0, 2, 4, 6],
        "geom": { "pc": hex(&o.geom), "type_reg": o.regs.value.map(|r| r[1]), "grade": g(&o.geom) },
        "regw": { "pc": hex(&o.regw), "device_reg": 3, "register_reg": 4, "value_reg": 5, "mask_reg": 6, "bank_mask": "0xff00",
                  "window_bank": "0x1f00", "grade": g(&o.regw) },
        "focus": { "pc": hex(&o.focus), "index_reg": 3, "entry_reg": 4, "entry_stride": "0x30",
                   "focus_byte": hex(&o.focus_byte), "grade": g(&o.focus) },
    });
    v
}

fn key_label(o: &GopOutcome, p: u32) -> String {
    o.phases.get(p as usize).map_or_else(|| format!("p{p}"), |x| x.label.clone())
}

/// One JSON line per geometry call: phase label, window type, rectangle (left, right, top, bottom). Nothing else.
#[must_use]
pub fn rect_log(o: &GopOutcome) -> String {
    let (Some(pc), Some(regs)) = (o.geom.value, o.regs.value) else { return String::new() };
    let mut s = String::new();
    for c in o.calls.iter().filter(|c| c.pc == pc) {
        let r = c.ltrb(regs[0] - 3);
        let line = json!({ "phase": key_label(o, c.phase), "type": c.args[regs[1] - 3], "ltrb": r });
        let _ = writeln!(s, "{line}");
    }
    s
}

/// The distinct non-empty rectangles of a phase with their window type.
fn boxes_of(o: &GopOutcome, pc: u32, regs: [usize; 3], phase: u32) -> Vec<(u32, [i32; 4])> {
    let set: BTreeSet<(u32, [i32; 4])> = o
        .calls
        .iter()
        .filter(|c: &&Call| c.pc == pc && c.phase == phase)
        .filter_map(|c| c.ltrb(regs[0] - 3).map(|r| (c.args[regs[1] - 3], r)))
        .collect();
    set.into_iter().collect()
}

/// Text-only boxes: each rectangle outlined with its window type digit on a 96 by 27 grid of the canvas.
#[must_use]
pub fn boxes(o: &GopOutcome) -> String {
    let (Some(pc), Some(regs), Some((w, h))) = (o.geom.value, o.regs.value, o.canvas.value) else {
        return "no rectangles: the geometry setter, its registers or the canvas is unknown\n".into();
    };
    let mut s = String::new();
    for (p, ph) in o.phases.iter().enumerate().filter(|(_, x)| x.key) {
        let bx = boxes_of(o, pc, regs, p as u32);
        let _ = writeln!(s, "== {} ({} distinct rectangles, canvas {w}x{h})", ph.label, bx.len());
        if bx.is_empty() {
            continue;
        }
        let mut grid = vec![vec![b'.'; 96]; 27];
        for (kind, r) in &bx {
            let sx = |v: i32| ((v.max(0) as u64 * 95) / u64::from(w)).min(95) as usize;
            let sy = |v: i32| ((v.max(0) as u64 * 26) / u64::from(h)).min(26) as usize;
            let (x0, x1, y0, y1) = (sx(r[0]), sx(r[1]), sy(r[2]), sy(r[3]));
            let ch = b'0' + (*kind % 10) as u8;
            for y in [y0, y1] {
                grid[y][x0..=x1].fill(ch);
            }
            for row in &mut grid[y0..=y1] {
                row[x0] = ch;
                row[x1] = ch;
            }
        }
        for row in grid {
            let _ = writeln!(s, "{}", String::from_utf8_lossy(&row));
        }
        for (kind, r) in &bx {
            let _ = writeln!(s, "type {kind}: left {} right {} top {} bottom {}", r[0], r[1], r[2], r[3]);
        }
    }
    s
}

fn row(s: &mut String, n: &str, f: &Found<u32>) {
    let v = f.value.map_or_else(|| "unknown".into(), |v| format!("{v:#x}"));
    let _ = writeln!(s, "- {n} [{}] {v}: {}", f.grade.letter(), f.evidence);
}

/// The text report.
#[must_use]
pub fn report(o: &GopOutcome) -> String {
    let mut s = format!("# OSD map discovery, family gop-windows: {}\n\nboot: {}\n", o.board, o.note);
    if let Some(e) = &o.walk_error {
        let _ = writeln!(s, "walk: {e}");
    }
    s.push_str("\n## Fields\n");
    row(&mut s, "geom.pc", &o.geom);
    row(&mut s, "regw.pc", &o.regw);
    row(&mut s, "focus.pc", &o.focus);
    row(&mut s, "state.ui_state", &o.ui_state);
    row(&mut s, "state.focus_byte", &o.focus_byte);
    let _ = writeln!(s, "- geom registers [{}] {:?}: {}", o.regs.grade.letter(), o.regs.value, o.regs.evidence);
    let _ = writeln!(s, "- canvas [{}] {:?}: {}", o.canvas.grade.letter(), o.canvas.value, o.canvas.evidence);
    s.push_str("\n## Static ranking (score, calls in the walk)\n");
    for (name, v) in [("geom", &o.stat.geom), ("regw", &o.stat.regw), ("focus", &o.stat.focus)] {
        for c in v {
            let n = o.calls.iter().filter(|x| x.pc == c.pc).count();
            let _ = writeln!(s, "- {name} {:#x}: {} / {n} calls; {}", c.pc, c.score, c.why.join("; "));
        }
    }
    s.push_str("\n## Per phase: geometry calls, distinct rectangles, focus calls\n");
    for (p, ph) in o.phases.iter().enumerate().filter(|(_, x)| x.key) {
        let geom = o.geom.value.map_or(0, |pc| o.calls.iter().filter(|c| c.pc == pc && c.phase == p as u32).count());
        let bx = o.geom.value.zip(o.regs.value).map_or(0, |(pc, r)| boxes_of(o, pc, r, p as u32).len());
        let foc = o.focus.value.map_or(0, |pc| o.calls.iter().filter(|c| c.pc == pc && c.phase == p as u32).count());
        let _ = writeln!(s, "- {}: {geom} geometry calls, {bx} rectangles, {foc} focus calls", ph.label);
    }
    s.push_str("\n## UI byte candidates\n");
    for u in &o.ui {
        let _ = writeln!(s, "- {:#x}: score {}, phases {:?}, values {:x?}", u.addr, u.score, u.phases, u.values);
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    fn call(phase: u32, ltrb: [u16; 4], kind: u32) -> Call {
        let mut b = vec![];
        for v in ltrb {
            b.extend(v.to_le_bytes());
        }
        b.resize(16, 0);
        Call { phase, pc: 0x100, args: [0x5000, 0, kind, 0x6000], mem: [None, None, None, Some(b)] }
    }

    fn outcome() -> GopOutcome {
        let phases = vec![crate::walk::Phase { label: "key:a".into(), key: true }];
        GopOutcome {
            board: "x".into(),
            note: String::new(),
            stat: crate::gop::GopStatic::default(),
            calls: vec![call(0, [200, 1550, 560, 1920], 0), call(0, [200, 1550, 0, 1040], 1), call(0, [0; 4], 0)],
            phases,
            walk_error: None,
            geom: Found::new(0x100, Grade::C, "t"),
            regw: Found::unknown("-"),
            focus: Found::new(0x200, Grade::I, "t"),
            regs: Found::new([6, 5, 3], Grade::C, "t"),
            ui_state: Found::new(0x4000, Grade::I, "t"),
            focus_byte: Found::unknown("-"),
            canvas: Found::new((3840, 2160), Grade::I, "t"),
            ui: vec![],
        }
    }

    #[test]
    fn the_map_parses_with_the_existing_parser_and_carries_the_family_block() {
        let o = outcome();
        let v = map_json(&o);
        let m = emu_osd::OsdMap::parse(&v.to_string()).unwrap();
        assert_eq!((m.draw, m.show, m.draw_regs), (0x100, 0x200, [5, 3, 4, 6]));
        assert_eq!(v["family"]["rect_order"], "ltrb");
    }

    #[test]
    fn empty_rectangles_are_not_logged_as_boxes_and_the_log_is_rectangles_only() {
        let o = outcome();
        assert_eq!(rect_log(&o).lines().count(), 3);
        assert!(rect_log(&o).lines().last().unwrap().contains("null"));
        let b = boxes(&o);
        assert!(b.contains("2 distinct rectangles"), "{b}");
    }
}
