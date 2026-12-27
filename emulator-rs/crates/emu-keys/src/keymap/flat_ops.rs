//! Reduced instruction forms for the flat state-graph walker, and a decoded view of an image ([`Program`]).
//! Only what the symbolic walk needs is kept; everything else is a register clobber. Nothing is executed.

#![allow(clippy::many_single_char_names)]

use super::image::AppImage;
use emu_aeon_decode::{Insn, Operand, decode};
use emu_core::Addr;

/// A comparison the walker understands (unsigned where it matters).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Rel {
    /// Equal.
    Eq,
    /// Not equal.
    Ne,
    /// Unsigned greater than.
    Gtu,
    /// Unsigned less than or equal.
    Leu,
}

/// A right-hand side: a register or an immediate.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Rhs {
    /// Register number.
    Reg(u8),
    /// Immediate.
    Imm(i64),
}

/// Binary arithmetic the walker folds on constants.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Bin {
    /// Add.
    Add,
    /// Subtract.
    Sub,
    /// Multiply.
    Mul,
    /// Shift left.
    Shl,
    /// Logical shift right.
    Shr,
}

/// A compare `ra rel rhs`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Test {
    /// Left register.
    pub ra: u8,
    /// Relation.
    pub rel: Rel,
    /// Right side.
    pub rhs: Rhs,
}

/// Reduced instruction.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Op {
    /// `rd = value` (movhi, movi, ori from r0).
    Set(u8, i64),
    /// `rd = ra + imm` (addi, mov with 0, extbz).
    Add(u8, u8, i64),
    /// `rd` receives something the walker does not model.
    Clobber(u8),
    /// `rd = ra op rhs`.
    Bin(Bin, u8, u8, Rhs),
    /// `rd = ra & imm`.
    And(u8, u8, i64),
    /// Load of `width` bytes: `rd = [ra + off]`.
    Load {
        /// Destination register.
        rd: u8,
        /// Displacement.
        off: i64,
        /// Base register.
        ra: u8,
        /// Bytes loaded.
        width: u8,
    },
    /// Store `rv` at `[ra + off]`.
    Store {
        /// Register stored.
        rv: u8,
        /// Displacement.
        off: i64,
        /// Base register.
        ra: u8,
    },
    /// Sets the flag.
    Cmp(Test),
    /// Branch to `target`; `test` is the fused compare or `None` for the flag; taken when it holds XOR `negate`.
    Branch {
        /// The fused compare, or `None` to use the flag.
        test: Option<Test>,
        /// Taken when the test fails.
        negate: bool,
        /// Branch target.
        target: u32,
    },
    /// Unconditional jump.
    Jump(u32),
    /// Call (the callee returns); the target when it is a direct call.
    Call(Option<u32>),
    /// `jr r9`: return.
    Return,
    /// `jr` through another register: the walk ends.
    Indirect,
    /// No effect on the walk.
    Nop,
}

fn reg(o: &Operand) -> Option<u8> {
    if let Operand::Reg(r) = o { u8::try_from(r.index()).ok() } else { None }
}

fn imm(o: &Operand) -> Option<i64> {
    if let Operand::Imm(v) = o { Some(i64::from(*v)) } else { None }
}

fn mem(o: &Operand) -> Option<(i64, u8)> {
    if let Operand::Mem { off, base } = o { Some((i64::from(*off), u8::try_from(base.index()).ok()?)) } else { None }
}

fn rel_of(name: &str) -> Option<Rel> {
    Some(match name {
        "eq" => Rel::Eq,
        "ne" => Rel::Ne,
        "gtu" => Rel::Gtu,
        "leu" => Rel::Leu,
        _ => return None,
    })
}

fn rhs_of(o: &Operand) -> Option<Rhs> {
    imm(o).map(Rhs::Imm).or_else(|| reg(o).map(Rhs::Reg))
}

/// Reduces one decoded instruction.
#[must_use]
pub fn reduce(insn: &Insn) -> Op {
    let m = insn.mnemonic();
    let base = m.rsplit('.').next().unwrap_or(&m);
    let o = insn.operands();
    let first = o.first().and_then(reg);
    let clobber = || first.map_or(Op::Nop, Op::Clobber);
    reduce_forms(base, &o).unwrap_or_else(clobber)
}

fn reduce_forms(base: &str, o: &[Operand]) -> Option<Op> {
    let (r0, r1, r2) = (o.first().and_then(reg), o.get(1).and_then(reg), o.get(2).and_then(reg));
    match (base, o.len()) {
        ("movhi", 2) => Some(Op::Set(r0?, imm(o.get(1)?)? << 16)),
        ("movi", 2) => Some(Op::Set(r0?, imm(o.get(1)?)?)),
        ("ori", 3) if r1 == Some(0) => Some(Op::Set(r0?, imm(o.get(2)?)?)),
        ("addi", 2) => Some(Op::Add(r0?, r0?, imm(o.get(1)?)?)),
        ("addi", 3) => Some(Op::Add(r0?, r1?, imm(o.get(2)?)?)),
        ("mul" | "muls", 3) => Some(Op::Bin(Bin::Mul, r0?, r1?, Rhs::Reg(r2?))),
        ("add", 3) => Some(Op::Bin(Bin::Add, r0?, r1?, Rhs::Reg(r2?))),
        ("add", 2) => Some(Op::Bin(Bin::Add, r0?, r0?, Rhs::Reg(r1?))),
        ("sub", 3) => Some(Op::Bin(Bin::Sub, r0?, r1?, Rhs::Reg(r2?))),
        ("slli", 3) => Some(Op::Bin(Bin::Shl, r0?, r1?, Rhs::Imm(imm(o.get(2)?)?))),
        ("srli", 3) => Some(Op::Bin(Bin::Shr, r0?, r1?, Rhs::Imm(imm(o.get(2)?)?))),
        ("andi", 3) => Some(Op::And(r0?, r1?, imm(o.get(2)?)?)),
        ("mov" | "extbz", 2) => Some(Op::Add(r0?, r1?, 0)),
        ("lbz" | "lbs" | "lhz" | "lhs" | "lwz", 2) => {
            let (off, ra) = mem(o.get(1)?)?;
            let width = match base {
                "lbz" | "lbs" => 1,
                "lhz" | "lhs" => 2,
                _ => 4,
            };
            Some(Op::Load { rd: r0?, off, ra, width })
        }
        ("sb" | "sh" | "sw", 2) => {
            let (off, ra) = mem(o.first()?)?;
            Some(Op::Store { rv: r1?, off, ra })
        }
        ("jal" | "jalr", 1) => Some(Op::Call(match o.first()? {
            Operand::Target(t) => Some(*t),
            _ => None,
        })),
        ("j", 1) => match o.first()? {
            Operand::Target(t) => Some(Op::Jump(*t)),
            _ => None,
        },
        ("jr", 1) => Some(if r0 == Some(9) { Op::Return } else { Op::Indirect }),
        ("bf" | "bnf", 1) => match o.first()? {
            Operand::Target(t) => Some(Op::Branch { test: None, negate: base == "bnf", target: *t }),
            _ => None,
        },
        _ => reduce_cmp(base, o, r0, r2),
    }
}

fn reduce_cmp(base: &str, o: &[Operand], r0: Option<u8>, _r2: Option<u8>) -> Option<Op> {
    let ra = r0?;
    if let Some(name) = base.strip_prefix("sf") {
        let name = name.strip_suffix('i').unwrap_or(name);
        return Some(Op::Cmp(Test { ra, rel: rel_of(name)?, rhs: rhs_of(o.get(1)?)? }));
    }
    let name = base.strip_prefix('b')?;
    let name = name.strip_suffix('i').unwrap_or(name);
    let Some(Operand::Target(target)) = o.get(2) else { return None };
    Some(Op::Branch {
        test: Some(Test { ra, rel: rel_of(name)?, rhs: rhs_of(o.get(1)?)? }),
        negate: false,
        target: *target,
    })
}

/// A linear decode of an image: `(address, op, length)` sorted by address.
#[derive(Clone, Debug, Default)]
pub struct Program {
    ops: Vec<(u32, Op, u8)>,
}

impl Program {
    /// Decodes the whole image linearly (undecodable bytes are skipped one at a time).
    #[must_use]
    pub fn from_image(img: &AppImage<'_>) -> Self {
        let mut ops = Vec::new();
        let bytes = img.slice(img.base(), img.len()).unwrap_or(&[]);
        let mut off = 0usize;
        while off < bytes.len() {
            let pc = img.base().wrapping_add(off as u32);
            let Some(Ok((insn, len))) = bytes.get(off..).map(|b| decode(Addr::new(pc), b)) else { break };
            let len = len.max(1);
            if !matches!(insn, Insn::Unknown { .. }) {
                ops.push((pc, reduce(&insn), len as u8));
            }
            off += len;
        }
        Self { ops }
    }

    /// A program from explicit ops (tests).
    #[must_use]
    pub fn from_ops(ops: Vec<(u32, Op, u8)>) -> Self {
        Self { ops }
    }

    /// The op at exactly `pc` and its length.
    #[must_use]
    pub fn at(&self, pc: u32) -> Option<(Op, u8)> {
        let i = self.ops.binary_search_by_key(&pc, |e| e.0).ok()?;
        self.ops.get(i).map(|e| (e.1, e.2))
    }

    /// Ops from `pc` to `end` (exclusive), in order.
    #[must_use]
    pub fn range(&self, pc: u32, end: u32) -> &[(u32, Op, u8)] {
        let lo = self.ops.partition_point(|e| e.0 < pc);
        let hi = self.ops.partition_point(|e| e.0 < end);
        self.ops.get(lo..hi).unwrap_or(&[])
    }

    /// The start of the function containing `pc`: the nearest earlier `addi r1,r1,-N` (a stack frame).
    #[must_use]
    pub fn function_start(&self, pc: u32) -> Option<u32> {
        let hi = self.ops.partition_point(|e| e.0 <= pc);
        self.ops.get(..hi)?.iter().rev().find(|e| matches!(e.1, Op::Add(1, 1, n) if n < 0)).map(|e| e.0)
    }

    /// Number of decoded instructions.
    #[must_use]
    pub fn len(&self) -> usize {
        self.ops.len()
    }

    /// True when nothing was decoded.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.ops.is_empty()
    }
}
