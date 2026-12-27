//! Forward constant tracking over one function: what each register holds, as far as straight-line code shows.
//! Anything the tracker cannot follow is `Unknown`, which the classifier treats as an unbounded pointer (fail closed).

use crate::item::{Item, Op};

/// What a register is known to hold.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Val {
    /// A known 32-bit constant.
    Const(u32),
    /// The stack pointer, or an address derived from it.
    Stack,
    /// Anything else.
    Unknown,
}

/// The 32 registers. `r0` always reads as zero (the executor's rule for `mfspr` and the stock constant idiom
/// `ori rD,r0,imm`); `r1` starts as the stack pointer.
#[derive(Clone, Debug)]
pub struct Regs([Val; 32]);

impl Default for Regs {
    fn default() -> Self {
        let mut r = [Val::Unknown; 32];
        r[0] = Val::Const(0);
        r[1] = Val::Stack;
        Self(r)
    }
}

fn imm(v: i64) -> u32 {
    v as u32
}

impl Regs {
    /// The value of register `n`.
    #[must_use]
    pub fn get(&self, n: u8) -> Val {
        self.0.get(usize::from(n)).copied().unwrap_or(Val::Unknown)
    }

    fn set(&mut self, n: u8, v: Val) {
        if n != 0
            && let Some(slot) = self.0.get_mut(usize::from(n))
        {
            *slot = v;
        }
    }

    /// Forget everything except `r0` and `r1` (a join point, a call).
    pub fn forget(&mut self) {
        for n in 2..32 {
            self.set(n, Val::Unknown);
        }
    }

    /// The value of an operand used as a source.
    fn source(&self, op: &Op) -> Val {
        match op {
            Op::Reg(r) => self.get(*r),
            Op::Imm(v) => Val::Const(imm(*v)),
            _ => Val::Unknown,
        }
    }

    /// Apply the effect of `item` on the registers.
    pub fn apply(&mut self, item: &Item) {
        let Some(Op::Reg(d)) = item.ops.first() else { return };
        let base = item.base();
        let no_dest = base.starts_with("sf") || base.starts_with("mtspr") || base == "jr" || base == "rfe";
        if no_dest || item.ops.iter().any(|o| matches!(o, Op::Target(_))) {
            return;
        }
        let v = if item.symbolic { Val::Unknown } else { self.compute(base, *d, item.ops.get(1..).unwrap_or(&[])) };
        self.set(*d, v);
    }

    fn compute(&self, base: &str, d: u8, rest: &[Op]) -> Val {
        // Two-operand forms (`bt.addi rD,imm`, `bt.add rD,rS`) mean rD = rD op x.
        let (a, b) = match rest {
            [x] => (self.get(d), self.source(x)),
            [x, y] => (self.source(x), self.source(y)),
            _ => return Val::Unknown,
        };
        match (base, rest) {
            ("movi" | "mov", [x]) => self.source(x),
            ("movhi", [Op::Imm(v)]) => Val::Const(imm(*v) << 16),
            _ => fold(base, a, b),
        }
    }
}

fn fold(base: &str, a: Val, b: Val) -> Val {
    match (a, b) {
        (Val::Const(x), Val::Const(y)) => match base {
            "add" | "addi" => Val::Const(x.wrapping_add(y)),
            "sub" | "subi" => Val::Const(x.wrapping_sub(y)),
            "or" | "ori" => Val::Const(x | y),
            "and" | "andi" => Val::Const(x & y),
            "xor" | "xori" => Val::Const(x ^ y),
            "slli" | "sll" => Val::Const(x.wrapping_shl(y & 31)),
            _ => Val::Unknown,
        },
        (Val::Stack, Val::Const(_)) if matches!(base, "add" | "addi" | "sub" | "subi") => Val::Stack,
        _ => Val::Unknown,
    }
}
