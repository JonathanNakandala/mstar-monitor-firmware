//! Jumps and conditional branches.

use crate::insn::Enc;
use crate::macros::named_enum;
use crate::operand::Operand;
use emu_core::Reg;

named_enum! {
    /// A comparison condition; the suffix of `sf*` and `b*` mnemonics. `s` is signed, `u` unsigned.
    pub enum Cond {
        Eq = "eq", Ne = "ne", Les = "les", Leu = "leu", Gts = "gts", Gtu = "gtu",
    }
}

/// A control-flow instruction. Targets are absolute. There is no delay slot.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum BranchInsn {
    /// `j` / `jal` to a target; `jal` writes the return address to r9 [C: SLEIGH `r9 = inst_next`].
    Jump {
        /// Encoding.
        enc: Enc,
        /// True for `jal`.
        link: bool,
        /// Absolute target.
        target: u32,
    },
    /// `jr` / `jalr` to a register.
    JumpReg {
        /// Encoding (always `Short`).
        enc: Enc,
        /// True for `jalr`.
        link: bool,
        /// Register holding the target.
        ra: Reg,
    },
    /// `bf` / `bnf`: branch if the flag is set / clear.
    Flag {
        /// Encoding.
        enc: Enc,
        /// True for `bf` (branch when the flag is set).
        set: bool,
        /// Absolute target.
        target: u32,
    },
    /// `b<cond> ra,rb,target`.
    CondRr {
        /// Encoding.
        enc: Enc,
        /// Condition.
        cond: Cond,
        /// Left operand.
        ra: Reg,
        /// Right operand.
        rb: Reg,
        /// Absolute target.
        target: u32,
    },
    /// `b<cond>i ra,imm,target` (the unsigned conditions compare against the sign-extended immediate's 32-bit pattern).
    CondRi {
        /// Encoding.
        enc: Enc,
        /// Condition.
        cond: Cond,
        /// Left operand.
        ra: Reg,
        /// Right operand.
        imm: i32,
        /// Absolute target.
        target: u32,
    },
}

pub(super) fn decode(enc: Enc, base: &str, ops: &[Operand]) -> Option<BranchInsn> {
    use Operand::{Imm, Reg, Target};
    match (base, ops) {
        ("j" | "jal", [Target(t)]) => Some(BranchInsn::Jump { enc, link: base == "jal", target: *t }),
        ("jr" | "jalr", [Reg(ra)]) => Some(BranchInsn::JumpReg { enc, link: base == "jalr", ra: *ra }),
        ("bf" | "bnf", [Target(t)]) => Some(BranchInsn::Flag { enc, set: base == "bf", target: *t }),
        (_, [Reg(ra), Reg(rb), Target(t)]) => Some(BranchInsn::CondRr {
            enc,
            cond: Cond::from_name(base.strip_prefix('b')?)?,
            ra: *ra,
            rb: *rb,
            target: *t,
        }),
        (_, [Reg(ra), Imm(imm), Target(t)]) => {
            let cond = Cond::from_name(base.strip_prefix('b')?.strip_suffix('i')?)?;
            Some(BranchInsn::CondRi { enc, cond, ra: *ra, imm: *imm, target: *t })
        }
        _ => None,
    }
}

impl BranchInsn {
    /// The encoding.
    #[must_use]
    pub fn enc(&self) -> Enc {
        match self {
            Self::Jump { enc, .. }
            | Self::JumpReg { enc, .. }
            | Self::Flag { enc, .. }
            | Self::CondRr { enc, .. }
            | Self::CondRi { enc, .. } => *enc,
        }
    }

    /// The vendor mnemonic.
    #[must_use]
    pub fn mnemonic(&self) -> String {
        let base = match self {
            Self::Jump { link, .. } => if *link { "jal" } else { "j" }.to_owned(),
            Self::JumpReg { link, .. } => if *link { "jalr" } else { "jr" }.to_owned(),
            Self::Flag { set, .. } => if *set { "bf" } else { "bnf" }.to_owned(),
            Self::CondRr { cond, .. } => format!("b{}", cond.name()),
            Self::CondRi { cond, .. } => format!("b{}i", cond.name()),
        };
        format!("{}.{base}", self.enc().prefix())
    }

    /// The printed operands.
    #[must_use]
    pub fn operands(&self) -> Vec<Operand> {
        match self {
            Self::Jump { target, .. } | Self::Flag { target, .. } => vec![Operand::Target(*target)],
            Self::JumpReg { ra, .. } => vec![Operand::Reg(*ra)],
            Self::CondRr { ra, rb, target, .. } => vec![Operand::Reg(*ra), Operand::Reg(*rb), Operand::Target(*target)],
            Self::CondRi { ra, imm, target, .. } => {
                vec![Operand::Reg(*ra), Operand::Imm(*imm), Operand::Target(*target)]
            }
        }
    }
}
