//! Static fingerprints: how much a function looks like the Dell's draw primitive (`osd_draw_primitive`) or `ShowWindow`.
//! The rules come from the Dell functions (a switch on the primitive kind through a bounded jump table, a rectangle read as
//! four half words at offsets 0, 2, 4 and 6 of one pointer, all four arguments consumed; `ShowWindow`: a bit-set test of a
//! window id with the id 0xffff as "none"). They match a compiler's idiom, not an address, so they carry to another build.

use crate::argflow::{ArgRoles, arg_roles};
use crate::code::{Code, Func, Ins};
use std::collections::BTreeSet;

/// A ranked candidate.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Cand {
    /// Entry address.
    pub pc: u32,
    /// Fingerprint score (higher is more alike).
    pub score: u32,
    /// Size in bytes.
    pub bytes: u32,
    /// Direct call sites.
    pub callers: u32,
    /// The rules that matched.
    pub why: Vec<String>,
    /// Argument roles read from the instructions (see `argflow`).
    pub args: ArgRoles,
}

pub(crate) fn head(b: &[Ins], n: usize) -> &[Ins] {
    b.get(..n.min(b.len())).unwrap_or(b)
}

fn saves(b: &[Ins]) -> usize {
    head(b, 20).iter().filter(|i| i.op == "sw" && i.mem(0).is_some_and(|(_, base)| base == 1)).count()
}

/// Distinct argument registers (r3 to r6) copied elsewhere in the first `n` instructions.
fn arg_moves(b: &[Ins], n: usize) -> usize {
    let s: BTreeSet<usize> =
        head(b, n).iter().filter(|i| i.op == "mov").filter_map(|i| i.reg(1).filter(|r| (3..=6).contains(r))).collect();
    s.len()
}

/// The most distinct offsets of {0, 2, 4, 6} read as half words from one base register in the first 40 instructions.
pub(crate) fn rect_loads(b: &[Ins]) -> usize {
    let mut best = 0;
    let bases: BTreeSet<usize> =
        head(b, 40).iter().filter(|i| i.op == "lhz" || i.op == "lhs").filter_map(|i| i.mem(1).map(|m| m.1)).collect();
    for base in bases {
        let offs: BTreeSet<i32> = head(b, 40)
            .iter()
            .filter(|i| i.op == "lhz" || i.op == "lhs")
            .filter_map(|i| i.mem(1).filter(|m| m.1 == base).map(|m| m.0))
            .filter(|o| [0, 2, 4, 6].contains(o))
            .collect();
        best = best.max(offs.len());
    }
    best
}

/// The bound of a jump-table switch: a compare against a small constant, then `slli 2`, `lwz`, `jr` (not the return).
pub(crate) fn switch_bound(b: &[Ins]) -> Option<i32> {
    for (k, j) in b.iter().enumerate() {
        if j.op != "jr" || j.reg(0) == Some(9) || k < 3 {
            continue;
        }
        let back = b.get(k.saturating_sub(14)..k)?;
        let has = |op: &str| back.iter().any(|i| i.op == op);
        if !(has("lwz") && back.iter().any(|i| i.op == "slli" && i.imm(2).or(i.imm(1)) == Some(2))) {
            continue;
        }
        let bound =
            back.iter().filter(|i| ["bgtui", "bgeui", "bltui", "bleui"].contains(&i.op.as_str())).find_map(|i| {
                i.ops.iter().find_map(|o| if let emu_aeon_decode::Operand::Imm(v) = o { Some(*v) } else { None })
            });
        if let Some(v) = bound.filter(|v| (3..=16).contains(v)) {
            return Some(v);
        }
    }
    None
}

fn callees(b: &[Ins]) -> usize {
    b.iter().filter(|i| i.op == "jal").filter_map(Ins::target).collect::<BTreeSet<_>>().len()
}

fn count(b: &[Ins], pred: impl Fn(&Ins) -> bool) -> usize {
    b.iter().filter(|i| pred(i)).count()
}

/// Draw primitive score and the rules that matched (maximum 14).
#[must_use]
pub fn score_draw(b: &[Ins], bytes: u32) -> (u32, Vec<String>) {
    let mut s = 0;
    let mut why = Vec::new();
    let mut add = |n: u32, w: String| {
        s += n;
        why.push(w);
    };
    if let Some(v) = switch_bound(b) {
        add(4, format!("jump-table switch bounded at {v}"));
    }
    match rect_loads(b) {
        4 => add(4, "rectangle read as four half words (0,2,4,6) from one pointer".into()),
        3 => add(2, "three of the four rectangle half words".into()),
        _ => {}
    }
    match arg_moves(b, 16) {
        4 => add(3, "all four arguments (r3..r6) copied in the prologue".into()),
        3 => add(1, "three arguments copied".into()),
        _ => {}
    }
    if saves(b) >= 6 {
        add(1, "saves six or more registers".into());
    }
    if callees(b) >= 5 {
        add(1, "five or more distinct callees".into());
    }
    if (120..=600).contains(&bytes) {
        add(1, "size 120 to 600 bytes".into());
    }
    (s, why)
}

/// `ShowWindow` score and the rules that matched (maximum 12).
#[must_use]
pub fn score_show(b: &[Ins], bytes: u32) -> (u32, Vec<String>) {
    let mut s = 0;
    let mut why = Vec::new();
    let mut add = |n: u32, w: &str| {
        s += n;
        why.push(w.to_owned());
    };
    let srl = count(b, |i| i.op == "srl");
    let bit = srl >= 1
        && count(b, |i| i.op == "srli" && (i.imm(2).or(i.imm(1)) == Some(5))) >= 1
        && count(b, |i| i.op == "andi" && i.imm(2).or(i.imm(1)) == Some(0x1f)) >= 1
        && count(b, |i| i.op == "andi" && i.imm(2).or(i.imm(1)) == Some(1)) >= 1;
    if bit {
        add(4, "bit-set test of a window id (srli 5, andi 0x1f, srl, andi 1)");
    }
    if bit && srl >= 2 {
        add(1, "the bit test twice (first window, then a range)");
    }
    if b.iter().any(|i| i.imm(2).or(i.imm(1)) == Some(0xffff)) {
        add(2, "the constant 0xffff (no window)");
    }
    if arg_moves(b, 12) >= 2 {
        add(2, "two arguments copied in the prologue");
    }
    if saves(b) >= 4 {
        add(1, "saves four or more registers");
    }
    if callees(b) >= 3 {
        add(1, "three or more distinct callees");
    }
    if bytes <= 500 {
        add(1, "size at most 500 bytes");
    }
    (s, why)
}

fn rank(code: &Code, top: usize, min: u32, f: impl Fn(&[Ins], u32) -> (u32, Vec<String>)) -> Vec<Cand> {
    let mut v: Vec<Cand> = code
        .funcs
        .iter()
        .filter_map(|func: &Func| {
            let (score, why) = f(code.body(func), func.bytes);
            (score >= min).then(|| Cand {
                pc: func.start,
                score,
                bytes: func.bytes,
                callers: code.callers.get(&func.start).copied().unwrap_or(0),
                why,
                args: arg_roles(code.body(func)),
            })
        })
        .collect();
    v.sort_by(|a, b| b.score.cmp(&a.score).then(a.pc.cmp(&b.pc)));
    v.truncate(top);
    v
}

/// The `top` best draw-primitive candidates scoring at least `min`.
#[must_use]
pub fn draw_candidates(code: &Code, top: usize, min: u32) -> Vec<Cand> {
    rank(code, top, min, score_draw)
}

/// The `top` best `ShowWindow` candidates scoring at least `min`.
#[must_use]
pub fn show_candidates(code: &Code, top: usize, min: u32) -> Vec<Cand> {
    rank(code, top, min, score_show)
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_aeon_decode::Operand::{Imm, Mem, Reg, Target};

    fn r(n: u8) -> emu_aeon_decode::Operand {
        Reg(emu_core::Reg::new(n).unwrap())
    }
    fn m(off: i32, b: u8) -> emu_aeon_decode::Operand {
        Mem { off, base: emu_core::Reg::new(b).unwrap() }
    }
    fn ins(op: &str, ops: Vec<emu_aeon_decode::Operand>) -> Ins {
        Ins::new(0, op, ops)
    }

    /// The shape of the Dell primitive, as instructions.
    pub(crate) fn draw_like() -> Vec<Ins> {
        let mut v = vec![ins("addi", vec![r(1), r(1), Imm(-0x50)])];
        v.extend((9..=14).map(|k| ins("sw", vec![m(0x4c - 4 * (i32::from(k) - 9), 1), r(k)])));
        v.extend((3..=6).map(|k| ins("mov", vec![r(10 + k), r(k)])));
        v.extend([0, 2, 4, 6].map(|o| ins("lhz", vec![r(3), m(o, 15)])));
        v.push(ins("bgtui", vec![r(11), Imm(9), Target(0x100)]));
        v.push(ins("slli", vec![r(7), r(11), Imm(2)]));
        v.push(ins("lwz", vec![r(7), m(0, 7)]));
        v.push(ins("jr", vec![r(7)]));
        v.extend((0..5).map(|k| ins("jal", vec![Target(0x1000 + k)])));
        v
    }

    fn show_like() -> Vec<Ins> {
        let mut v = vec![ins("addi", vec![r(1), r(1), Imm(-0x20)])];
        v.extend((9..=12).map(|k| ins("sw", vec![m(4 * i32::from(k), 1), r(k)])));
        v.push(ins("mov", vec![r(11), r(3)]));
        v.push(ins("mov", vec![r(13), r(4)]));
        v.push(ins("ori", vec![r(6), r(0), Imm(0xffff)]));
        for _ in 0..2 {
            v.extend([
                ins("srli", vec![r(7), r(3), Imm(5)]),
                ins("andi", vec![r(6), r(3), Imm(0x1f)]),
                ins("srl", vec![r(7), r(5), r(6)]),
                ins("andi", vec![r(7), r(7), Imm(1)]),
            ]);
        }
        v.extend((0..3).map(|k| ins("jal", vec![Target(0x2000 + k)])));
        v
    }

    #[test]
    fn the_dell_shape_scores_high_and_a_plain_function_low() {
        let (s, why) = score_draw(&draw_like(), 200);
        assert_eq!(s, 14, "{why:?}");
        let plain = vec![ins("addi", vec![r(1), r(1), Imm(-8)]), ins("jr", vec![r(9)])];
        assert_eq!(score_draw(&plain, 8).0, 0);
        assert!(score_show(&draw_like(), 200).0 < 6);
    }

    #[test]
    fn show_window_shape() {
        let (s, why) = score_show(&show_like(), 335);
        assert_eq!(s, 12, "{why:?}");
        assert!(score_draw(&show_like(), 335).0 < 5);
    }

    #[test]
    fn a_return_is_not_a_switch() {
        let mut b = draw_like();
        let k = b.iter().position(|i| i.op == "jr").unwrap();
        b[k] = ins("jr", vec![r(9)]);
        assert_eq!(switch_bound(&b), None);
    }
}
