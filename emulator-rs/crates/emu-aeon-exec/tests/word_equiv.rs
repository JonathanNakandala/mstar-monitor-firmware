//! The pure word-generic ALU core against the executor's former inline behaviour (copied below as `old`), on boundary
//! and pseudo-random vectors, for every op, with the quirk switch `mul_sets_high` on and off.

use emu_aeon_decode::{AluImmOp, AluOp, AluRiOp, AluRrOp, Cond};
use emu_aeon_exec::Quirks;
use emu_aeon_exec::pure::{alu, alu_imm, alu_ri, alu_rr, holds};

/// The pre-refactor code, verbatim in behaviour. Results are `(value, cy, ov, mul_high)`.
mod old {
    use super::*;
    pub(super) type Out = (u32, Option<bool>, Option<bool>, Option<u32>);
    fn carry(a: u32, b: u32) -> bool {
        a.overflowing_add(b).1
    }
    fn scarry(a: u32, b: u32) -> bool {
        (a as i32).overflowing_add(b as i32).1
    }
    pub(super) fn sar(a: u32, n: u32) -> u32 {
        ((a as i32) >> n.min(31)) as u32
    }
    pub(super) fn shl(a: u32, n: u32) -> u32 {
        a.checked_shl(n).unwrap_or(0)
    }
    pub(super) fn shr(a: u32, n: u32) -> u32 {
        a.checked_shr(n).unwrap_or(0)
    }
    pub(super) fn rrr(op: AluOp, a: u32, b: u32, cy: u32, mul_sets_high: bool) -> Out {
        let mut o: Out = (0, None, None, None);
        o.0 = match op {
            AluOp::Add => {
                o.1 = Some(carry(a, b));
                a.wrapping_add(b)
            }
            AluOp::Sub => {
                o.1 = Some(a < b);
                a.wrapping_sub(b)
            }
            AluOp::Subb => {
                let diff = a.wrapping_sub(b);
                o.1 = Some(a < b || diff < cy);
                diff.wrapping_sub(cy)
            }
            AluOp::Addc => {
                let sum = a.wrapping_add(b);
                o.1 = Some(carry(a, b) || carry(sum, cy));
                sum.wrapping_add(cy)
            }
            AluOp::Mul => {
                if mul_sets_high {
                    o.3 = Some(((i64::from(a as i32) * i64::from(b as i32)) >> 32) as u32);
                }
                a.wrapping_mul(b)
            }
            AluOp::Mulu => {
                let p = u64::from(a) * u64::from(b);
                o.3 = Some((p >> 32) as u32);
                p as u32
            }
            AluOp::Div => (a as i32).wrapping_div(b as i32) as u32,
            AluOp::Divu => a / b,
            AluOp::And => a & b,
            AluOp::Or => a | b,
            AluOp::Xor => a ^ b,
            AluOp::Nand => !(a & b),
            AluOp::Sll => shl(a, b & 31),
            AluOp::Srl => shr(a, b & 31),
            AluOp::Sra => sar(a, b & 31),
            AluOp::Ror => a.rotate_right(b & 31),
        };
        o
    }
    pub(super) fn rr(op: AluRrOp, d: u32, a: u32) -> Option<Out> {
        let mut o: Out = (0, None, None, None);
        o.0 = match op {
            AluRrOp::Mov => a,
            AluRrOp::Add => {
                o.1 = Some(carry(d, a));
                d.wrapping_add(a)
            }
            AluRrOp::Extbz => a & 0xff,
            AluRrOp::Extbs => i32::from(a as u8 as i8) as u32,
            AluRrOp::Exthz => a & 0xffff,
            AluRrOp::Exths => i32::from(a as u16 as i16) as u32,
            AluRrOp::Ff1 => {
                if a == 0 {
                    0
                } else {
                    a.trailing_zeros() + 1
                }
            }
            AluRrOp::Clz => {
                if a == 0 {
                    u32::MAX
                } else {
                    a.leading_zeros()
                }
            }
            AluRrOp::Fl1 => return None,
        };
        Some(o)
    }
    pub(super) fn ri(op: AluRiOp, d: u32, imm: u32) -> Out {
        let mut o: Out = (0, None, None, None);
        o.0 = match op {
            AluRiOp::Movi => imm,
            AluRiOp::Addi => {
                o.1 = Some(carry(d, imm));
                d.wrapping_add(imm)
            }
            AluRiOp::Movhi => imm << 16,
        };
        o
    }
    pub(super) fn imm(op: AluImmOp, a: u32, k: u32, cin: u32) -> Out {
        let mut o: Out = (0, None, None, None);
        o.0 = match op {
            AluImmOp::Addi => {
                o.1 = Some(carry(a, k));
                a.wrapping_add(k)
            }
            AluImmOp::Andi => a & k,
            AluImmOp::Ori => a | k,
            AluImmOp::Xori => a ^ k,
            AluImmOp::Muli => a.wrapping_mul(k),
            AluImmOp::Addic => {
                let sum = a.wrapping_add(k);
                o.1 = Some(carry(a, k) || carry(sum, cin));
                o.2 = Some(scarry(a, k) ^ scarry(sum, cin));
                sum.wrapping_add(cin)
            }
            AluImmOp::Slli => shl(a, k),
            AluImmOp::Srli => shr(a, k),
            AluImmOp::Srai => sar(a, k),
            AluImmOp::Rori => a.rotate_right(k & 31),
        };
        o
    }
    pub(super) fn holds(cond: Cond, a: u32, b: u32) -> bool {
        match cond {
            Cond::Eq => a == b,
            Cond::Ne => a != b,
            Cond::Les => (a as i32) <= (b as i32),
            Cond::Leu => a <= b,
            Cond::Gts => (a as i32) > (b as i32),
            Cond::Gtu => a > b,
        }
    }
}

#[rustfmt::skip]
const RRR: [AluOp; 16] = [AluOp::Add, AluOp::Sub, AluOp::Subb, AluOp::Addc, AluOp::Mul, AluOp::Mulu, AluOp::Div, AluOp::Divu, AluOp::And, AluOp::Or, AluOp::Xor, AluOp::Nand, AluOp::Sll, AluOp::Srl, AluOp::Sra, AluOp::Ror];
#[rustfmt::skip]
const RR: [AluRrOp; 9] = [AluRrOp::Mov, AluRrOp::Add, AluRrOp::Extbz, AluRrOp::Extbs, AluRrOp::Exthz, AluRrOp::Exths, AluRrOp::Ff1, AluRrOp::Clz, AluRrOp::Fl1];
const RI: [AluRiOp; 3] = [AluRiOp::Movi, AluRiOp::Addi, AluRiOp::Movhi];
#[rustfmt::skip]
const IMM: [AluImmOp; 10] = [AluImmOp::Addi, AluImmOp::Andi, AluImmOp::Ori, AluImmOp::Xori, AluImmOp::Muli, AluImmOp::Addic, AluImmOp::Slli, AluImmOp::Srli, AluImmOp::Srai, AluImmOp::Rori];
const CONDS: [Cond; 6] = [Cond::Eq, Cond::Ne, Cond::Les, Cond::Leu, Cond::Gts, Cond::Gtu];

/// Boundary values plus shift amounts around and above the width, then 600 xorshift values.
fn values() -> Vec<u32> {
    let mut v = vec![
        0,
        1,
        2,
        3,
        7,
        8,
        15,
        16,
        17,
        30,
        31,
        32,
        33,
        63,
        64,
        0xff,
        0x100,
        0x7f,
        0x80,
        0x7fff,
        0x8000,
        0xffff,
        0x1_0000,
        0x7fff_fffe,
        0x7fff_ffff,
        0x8000_0000,
        0x8000_0001,
        0xffff_fffe,
        0xffff_ffff,
        0xdead_beef,
    ];
    let mut x = 0x2545_f491_u32;
    for _ in 0..600 {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        v.push(x);
    }
    v
}

fn pairs() -> Vec<(u32, u32)> {
    let v = values();
    let mut p: Vec<(u32, u32)> = v.iter().take(30).flat_map(|&a| v.iter().take(30).map(move |&b| (a, b))).collect();
    p.extend(v.iter().zip(v.iter().skip(1)).map(|(&a, &b)| (a, b)));
    p.extend(v.iter().map(|&a| (a, 0x9e37_79b9u32.wrapping_mul(a | 1))));
    p
}

fn same(new: emu_aeon_exec::word::AluOut<u32>, old: old::Out, ctx: &str) {
    assert_eq!((new.result, new.cy, new.ov, new.mul_high), old, "{ctx}");
}

#[test]
fn three_register_ops_match_for_both_quirk_settings_and_both_carries() {
    let mut n = 0;
    for mul_sets_high in [false, true] {
        let quirks = Quirks { mul_sets_high, ..Quirks::default() };
        for (a, b) in pairs() {
            for cy in [false, true] {
                for op in RRR {
                    if b == 0 && matches!(op, AluOp::Div | AluOp::Divu) {
                        continue; // the executor stops before calling the core
                    }
                    same(
                        alu(op, a, b, cy, &quirks),
                        old::rrr(op, a, b, u32::from(cy), mul_sets_high),
                        &format!("{op:?} {a:#x} {b:#x} cy={cy} q={mul_sets_high}"),
                    );
                    n += 1;
                }
            }
        }
    }
    assert!(n > 100_000);
}

#[test]
fn shifts_at_and_above_the_width_give_zero_or_the_sign() {
    let q = Quirks::default();
    for amount in [32u32, 33, 63, 64, 0x8000_0000, u32::MAX] {
        // register forms mask the amount to five bits; immediate forms do not
        assert_eq!(alu(AluOp::Sll, 0x8000_0001u32, amount, false, &q).result, 0x8000_0001u32 << (amount & 31));
        assert_eq!(alu_imm(AluImmOp::Slli, 0x8000_0001u32, amount, false).result, 0, "{amount}");
        assert_eq!(alu_imm(AluImmOp::Srli, 0x8000_0001u32, amount, false).result, 0, "{amount}");
        assert_eq!(alu_imm(AluImmOp::Srai, 0x8000_0001u32, amount, false).result, u32::MAX, "{amount}");
        assert_eq!(alu_imm(AluImmOp::Srai, 0x7fff_ffffu32, amount, false).result, 0, "{amount}");
    }
}

#[test]
fn two_register_and_register_immediate_forms_match() {
    for (d, a) in pairs() {
        for op in RR {
            match (alu_rr(op, d, a), old::rr(op, d, a)) {
                (Some(n), Some(o)) => same(n, o, &format!("{op:?} {d:#x} {a:#x}")),
                (n, o) => assert!(n.is_none() && o.is_none(), "{op:?}"),
            }
        }
        for op in RI {
            same(alu_ri(op, d, a), old::ri(op, d, a), &format!("{op:?} {d:#x} {a:#x}"));
        }
        for op in IMM {
            for cy in [false, true] {
                same(
                    alu_imm(op, d, a, cy),
                    old::imm(op, d, a, u32::from(cy)),
                    &format!("{op:?} {d:#x} {a:#x} cy={cy}"),
                );
            }
        }
    }
}

#[test]
fn compare_conditions_match() {
    for (a, b) in pairs() {
        for cond in CONDS {
            assert_eq!(holds(cond, a, b), old::holds(cond, a, b), "{cond:?} {a:#x} {b:#x}");
        }
    }
}
