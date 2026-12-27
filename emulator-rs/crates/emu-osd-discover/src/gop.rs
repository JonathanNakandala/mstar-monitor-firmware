//! Rule set of the second OSD family, the one KTC M27P20P and Cooler Master GP27U share: no software draw primitive of
//! the Dell shape; the menu is a handful of hardware graphics windows (the `SoC`'s graphics output bank at 0x1f00), and the code
//! programs them through one register-write function. Three functions carry the observable record:
//!
//! 1. the window geometry setter: a bounded switch on a window type, a rectangle read as half words at 0, 2, 4, 6 of one
//!    pointer (left, right, top, bottom: the code subtracts them to a width and a height), and a run of calls to the register
//!    writer with the mask 0xffff and bank-0x1f offsets;
//! 2. the register writer (device, register, value, mask), which tests the register's bank (0x2800, 0x2f00, 0xff00) and is
//!    called from many sites with the mask 0xffff;
//! 3. the item focus setter: called from every menu page with an item index and a 0x30-byte item entry, reads the UI state
//!    byte and the byte after it (the focused item), compares with 0xff and tests flag bits 0x2 and 0x20.
//!
//! The rules match compiler idioms, not addresses; the dynamic stage (`gopwalk`) confirms them on a run.

use crate::code::{Code, Func, Ins};
use crate::feature::{head, switch_bound};
use std::collections::{BTreeMap, BTreeSet};

/// Which rule family a board's OSD code belongs to.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Family {
    /// The Dell shape: a software draw primitive and `ShowWindow`.
    DrawPrimitive,
    /// Hardware graphics windows programmed through a register writer (KTC, GP27U).
    GopWindows,
}

/// A ranked function of the second family.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GopCand {
    /// Entry address.
    pub pc: u32,
    /// Fingerprint score.
    pub score: u32,
    /// The rules that matched.
    pub why: Vec<String>,
    /// Direct call sites.
    pub callers: u32,
}

fn imm_last(i: &Ins) -> Option<i32> {
    i.ops.last().and_then(|_| i.imm(i.ops.len() - 1))
}

/// True if offsets 0, 2, 4 and 6 are all read as half words from one base register anywhere in the body.
pub(crate) fn ltrb_loads(b: &[Ins]) -> bool {
    let bases: BTreeSet<usize> =
        b.iter().filter(|i| i.op == "lhz" || i.op == "lhs").filter_map(|i| i.mem(1).map(|m| m.1)).collect();
    bases.iter().any(|&base| {
        let offs: BTreeSet<i32> = b
            .iter()
            .filter(|i| i.op == "lhz" || i.op == "lhs")
            .filter_map(|i| i.mem(1).filter(|m| m.1 == base).map(|m| m.0))
            .collect();
        [0, 2, 4, 6].iter().all(|o| offs.contains(o))
    })
}

/// Call targets that follow `ori r6,r0,0xffff` (the "whole register" mask) within four instructions, with the counts.
#[must_use]
pub fn masked_calls(b: &[Ins]) -> BTreeMap<u32, u32> {
    let mut out = BTreeMap::new();
    for (k, i) in b.iter().enumerate() {
        let Some(t) = (i.op == "jal").then(|| i.target()).flatten() else { continue };
        let lo = k.saturating_sub(4);
        if b[lo..k]
            .iter()
            .any(|p| p.op == "ori" && p.reg(0) == Some(6) && p.reg(1) == Some(0) && imm_last(p) == Some(0xffff))
        {
            *out.entry(t).or_insert(0) += 1;
        }
    }
    out
}

/// Distinct `ori` immediates inside the 0x1f00 register bank (low 16 bits 0x1f00 to 0x1fff).
fn bank_offsets(b: &[Ins]) -> usize {
    b.iter()
        .filter(|i| i.op == "ori")
        .filter_map(imm_last)
        .filter(|v| (0x1f00..0x2000).contains(v))
        .collect::<BTreeSet<_>>()
        .len()
}

/// Geometry setter score and rules (maximum 12).
#[must_use]
pub fn score_geom(b: &[Ins], bytes: u32) -> (u32, Vec<String>) {
    let (mut s, mut why) = (0, Vec::new());
    let mut add = |n: u32, w: String| {
        s += n;
        why.push(w);
    };
    if ltrb_loads(b) {
        add(3, "a rectangle read as half words at 0, 2, 4, 6 of one pointer".into());
    }
    if let Some(v) = switch_bound(b) {
        add(2, format!("jump-table switch bounded at {v}"));
    }
    let masked = masked_calls(b);
    let top = masked.values().copied().max().unwrap_or(0);
    if top >= 6 {
        add(3, format!("{top} calls to one register writer with the mask 0xffff"));
    }
    let off = bank_offsets(b);
    if off >= 3 {
        add(3, format!("{off} distinct offsets of the 0x1f00 register bank"));
    }
    if (200..=1400).contains(&bytes) {
        add(1, "size 200 to 1400 bytes".into());
    }
    (s, why)
}

/// Register writer score and rules (maximum 9): the bank tests and the many masked call sites are seen from outside, so the
/// caller passes `masked_sites`, the number of `ori r6,r0,0xffff` call sites that target this function.
#[must_use]
pub fn score_regw(b: &[Ins], masked_sites: u32) -> (u32, Vec<String>) {
    let (mut s, mut why) = (0, Vec::new());
    let mut add = |n: u32, w: String| {
        s += n;
        why.push(w);
    };
    let has = |v: i32| b.iter().any(|i| i.imm(1) == Some(v) || i.imm(2) == Some(v));
    if has(0x2800) && has(0x2f00) {
        add(4, "register bank tests against 0x2800 and 0x2f00".into());
    }
    if has(0xff00) {
        add(1, "the bank mask 0xff00".into());
    }
    if masked_sites >= 20 {
        add(3, format!("{masked_sites} call sites pass the mask 0xffff"));
    }
    if head(b, 20).iter().filter(|i| i.op == "mov" && i.reg(1).is_some_and(|r| (3..=6).contains(&r))).count() >= 3 {
        add(1, "three or four arguments copied in the prologue".into());
    }
    (s, why)
}

/// Item focus setter score and rules (maximum 10).
#[must_use]
pub fn score_focus(b: &[Ins], bytes: u32, callers: u32) -> (u32, Vec<String>) {
    let (mut s, mut why) = (0, Vec::new());
    let mut add = |n: u32, w: String| {
        s += n;
        why.push(w);
    };
    if callers >= 20 {
        add(2, format!("{callers} direct call sites (one per menu page transition)"));
    }
    let cmp_ff = b.iter().filter(|i| i.op == "sfeqi" && imm_last(i) == Some(0xff)).count();
    if cmp_ff >= 2 {
        add(2, "compares with 0xff (no item) twice".into());
    }
    let bit = |m: i32| b.iter().any(|i| i.op == "andi" && imm_last(i) == Some(m));
    if bit(2) && bit(0x20) {
        add(2, "tests the flag bits 0x2 and 0x20 of the item word".into());
    }
    let lbz: Vec<i32> = b.iter().filter(|i| i.op == "lbz").filter_map(|i| i.mem(1).map(|m| m.0)).collect();
    if lbz.iter().any(|a| lbz.contains(&(a + 1))) {
        add(2, "reads two adjacent state bytes (the UI state and the focus)".into());
    }
    if b.iter().take(14).filter(|i| i.op == "mov" && i.reg(1).is_some_and(|r| (3..=4).contains(&r))).count() >= 2 {
        add(1, "item index and item entry copied in the prologue".into());
    }
    if bytes <= 500 {
        add(1, "size at most 500 bytes".into());
    }
    (s, why)
}

fn ranked(code: &Code, top: usize, min: u32, f: impl Fn(&Code, &Func) -> (u32, Vec<String>)) -> Vec<GopCand> {
    let mut v: Vec<GopCand> = code
        .funcs
        .iter()
        .filter_map(|func| {
            let (score, why) = f(code, func);
            let callers = code.callers.get(&func.start).copied().unwrap_or(0);
            (score >= min).then_some(GopCand { pc: func.start, score, why, callers })
        })
        .collect();
    v.sort_by(|a, b| b.score.cmp(&a.score).then(a.pc.cmp(&b.pc)));
    v.truncate(top);
    v
}

/// The three candidate lists of the second family.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct GopStatic {
    /// Geometry setters.
    pub geom: Vec<GopCand>,
    /// Register writers.
    pub regw: Vec<GopCand>,
    /// Item focus setters.
    pub focus: Vec<GopCand>,
}

/// Ranks the functions of `code` against the three rules.
#[must_use]
pub fn scan(code: &Code, top: usize) -> GopStatic {
    let mut sites: BTreeMap<u32, u32> = BTreeMap::new();
    for f in &code.funcs {
        for (t, n) in masked_calls(code.body(f)) {
            *sites.entry(t).or_insert(0) += n;
        }
    }
    GopStatic {
        geom: ranked(code, top, 7, |c, f| score_geom(c.body(f), f.bytes)),
        regw: ranked(code, top, 6, |c, f| score_regw(c.body(f), sites.get(&f.start).copied().unwrap_or(0))),
        focus: ranked(code, top, 7, |c, f| {
            score_focus(c.body(f), f.bytes, c.callers.get(&f.start).copied().unwrap_or(0))
        }),
    }
}

/// Which family the static scores point to: the second when its best geometry setter and register writer both score well
/// and the Dell-shape best (`dell_best`, maximum 14) is below 12. A tie goes to the Dell family (the older, calibrated one).
#[must_use]
pub fn detect(s: &GopStatic, dell_best: u32) -> Family {
    let g = s.geom.first().map_or(0, |c| c.score);
    let r = s.regw.first().map_or(0, |c| c.score);
    if g >= 9 && r >= 7 && dell_best < 12 { Family::GopWindows } else { Family::DrawPrimitive }
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_aeon_decode::Operand::{Imm, Mem, Reg, Target};

    fn r(n: u8) -> emu_aeon_decode::Operand {
        Reg(emu_core::Reg::new(n).unwrap())
    }
    fn ins(op: &str, ops: Vec<emu_aeon_decode::Operand>) -> Ins {
        Ins::new(0, op, ops)
    }

    fn geom_like() -> Vec<Ins> {
        let mut v = vec![ins("addi", vec![r(1), r(1), Imm(-0x30)])];
        v.extend([0, 2, 4, 6].map(|o| ins("lhz", vec![r(7), Mem { off: o, base: emu_core::Reg::new(11).unwrap() }])));
        v.extend([
            ins("bgtui", vec![r(12), Imm(7), Target(0x100)]),
            ins("slli", vec![r(7), r(12), Imm(2)]),
            ins("lwz", vec![r(7), Mem { off: 0, base: emu_core::Reg::new(7).unwrap() }]),
            ins("jr", vec![r(7)]),
        ]);
        for off in [0x1f08, 0x1f0a, 0x1f0c, 0x1f10, 0x1f64, 0x1f68] {
            v.extend([
                ins("ori", vec![r(4), r(10), Imm(off)]),
                ins("ori", vec![r(6), r(0), Imm(0xffff)]),
                ins("jal", vec![Target(0x5000)]),
            ]);
        }
        v
    }

    #[test]
    fn the_geometry_shape_scores_high_and_a_plain_function_low() {
        let (s, why) = score_geom(&geom_like(), 300);
        assert_eq!(s, 12, "{why:?}");
        assert_eq!(score_geom(&[ins("addi", vec![r(1), r(1), Imm(-8)])], 8).0, 0);
        assert_eq!(masked_calls(&geom_like()).get(&0x5000), Some(&6));
    }

    #[test]
    fn the_family_is_chosen_only_when_the_dell_shape_is_missing() {
        let c = |score| GopCand { pc: 1, score, why: vec![], callers: 0 };
        let s = GopStatic { geom: vec![c(10)], regw: vec![c(8)], focus: vec![] };
        assert_eq!(detect(&s, 10), Family::GopWindows);
        assert_eq!(detect(&s, 13), Family::DrawPrimitive);
        assert_eq!(detect(&GopStatic::default(), 0), Family::DrawPrimitive);
    }
}
