//! `Word` for [`Term`]: the same operations as `impl Word for u32`, building terms instead of computing values.
//! The shapes follow the sleigh-side terms (`bvadd`, extract of the 33-bit sum for carries, `bvshl`/`bvlshr`/`bvashr`
//! for the shifts, which already give 0 or the sign for amounts of 32 or more) so a miter closes by hashing.

use crate::term::{Bit, Node, Term, node};
use emu_aeon_exec::word::Word;

fn k(v: u64) -> Term {
    Term::constant(32, v)
}

/// `a & mask` when `a` is already `x & mask` with the same constant: the only simplification (the shift forms in
/// the executor mask an already masked amount).
fn and_masked(a: Term, b: Term) -> Option<Term> {
    let (Some((Node::Const(_), _)), Some((Node::Bin("bvand", _, m), _))) = (node(b.0), node(a.0)) else { return None };
    (m == b.0).then_some(a)
}

/// Index-th bit of `a` as a one-bit term.
fn bit_at(a: Term, i: u32) -> Bit {
    a.extract(i, i).as_bit()
}

impl Word for Term {
    type Bit = Bit;

    fn lit(v: u32) -> Self {
        k(u64::from(v))
    }
    fn add(self, b: Self) -> Self {
        Self::bin("bvadd", self, b)
    }
    fn sub(self, b: Self) -> Self {
        Self::bin("bvsub", self, b)
    }
    fn mul(self, b: Self) -> Self {
        Self::bin("bvmul", self, b)
    }
    fn mulhs(self, b: Self) -> Self {
        Self::bin("bvmul", self.sext(32), b.sext(32)).extract(63, 32)
    }
    fn mulhu(self, b: Self) -> Self {
        Self::bin("bvmul", self.zext(32), b.zext(32)).extract(63, 32)
    }
    fn sdiv(self, b: Self) -> Self {
        Self::bin("bvsdiv", self, b)
    }
    fn udiv(self, b: Self) -> Self {
        Self::bin("bvudiv", self, b)
    }
    fn and(self, b: Self) -> Self {
        and_masked(self, b).unwrap_or_else(|| Self::bin("bvand", self, b))
    }
    fn or(self, b: Self) -> Self {
        Self::bin("bvor", self, b)
    }
    fn xor(self, b: Self) -> Self {
        Self::bin("bvxor", self, b)
    }
    fn not(self) -> Self {
        Self::un("bvnot", self)
    }
    fn shl(self, n: Self) -> Self {
        Self::bin("bvshl", self, n)
    }
    fn shr(self, n: Self) -> Self {
        Self::bin("bvlshr", self, n)
    }
    fn sar(self, n: Self) -> Self {
        Self::bin("bvashr", self, n)
    }
    fn ror(self, n: Self) -> Self {
        // The rotate: (a >> n) | (a << (32 - n)) with n masked to 0..31 (a shift by 32 gives 0, so n = 0 is exact).
        let n = n.and(k(31));
        Self::bin("bvlshr", self, n).or(Self::bin("bvshl", self, k(32).sub(n)))
    }
    fn sext8(self) -> Self {
        self.extract(7, 0).sext(24)
    }
    fn sext16(self) -> Self {
        self.extract(15, 0).sext(16)
    }
    fn ff1(self) -> Self {
        // 1 + index of the lowest set bit, 0 for 0: nested ite from the highest bit down.
        (0..32).rev().fold(k(0), |rest, i| Self::pick(bit_at(self, i), k(u64::from(i) + 1), rest))
    }
    fn clz(self) -> Self {
        // Leading zeros, all ones for 0 (the vendor simulator's -1).
        (0..32).fold(k(0xffff_ffff), |rest, i| Self::pick(bit_at(self, i), k(u64::from(31 - i)), rest))
    }
    fn carry(self, b: Self) -> Bit {
        Self::bin("bvadd", self.zext(1), b.zext(1)).extract(32, 32).as_bit()
    }
    fn scarry(self, b: Self) -> Bit {
        let s = Self::bin("bvadd", self.sext(1), b.sext(1));
        Self::bin("bvxor", s.extract(32, 32), s.extract(31, 31)).as_bit()
    }
    fn ltu(self, b: Self) -> Bit {
        Self::cmp("bvult", self, b)
    }
    fn lts(self, b: Self) -> Bit {
        Self::cmp("bvslt", self, b)
    }
    fn eq(self, b: Self) -> Bit {
        Self::cmp("=", self, b)
    }
    fn bit_or(x: Bit, y: Bit) -> Bit {
        Term::bin("bvor", x.term(), y.term()).as_bit()
    }
    fn bit_xor(x: Bit, y: Bit) -> Bit {
        Term::bin("bvxor", x.term(), y.term()).as_bit()
    }
    fn bit_not(x: Bit) -> Bit {
        Term::un("bvnot", x.term()).as_bit()
    }
    fn bit_word(x: Bit) -> Self {
        x.term().zext(31)
    }
}
