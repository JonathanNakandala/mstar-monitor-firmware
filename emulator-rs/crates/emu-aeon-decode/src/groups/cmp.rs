//! Compares that set the flag (`sf*`).

use super::branch::Cond;
use crate::insn::Enc;
use crate::operand::Operand;
use emu_core::Reg;

/// A compare instruction. `F = ra cond rb`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum CmpInsn {
    /// Register against register.
    Rr {
        /// Encoding.
        enc: Enc,
        /// Condition.
        cond: Cond,
        /// Left operand.
        ra: Reg,
        /// Right operand.
        rb: Reg,
    },
    /// Register against immediate (sign extended; the unsigned conditions compare the 32-bit pattern).
    Ri {
        /// Encoding.
        enc: Enc,
        /// Condition.
        cond: Cond,
        /// Left operand.
        ra: Reg,
        /// Right operand.
        imm: i32,
    },
    /// The 16-bit `bt.sf<cond>i_minus32769 rA`: compare against the fixed immediate -32769 [I: from the vendor name; the
    /// Python decoder calls the same four forms `FIXED_COMPARISONS`]. Only `Gtu`, `Leu`, `Gts`, `Les` exist.
    Fixed {
        /// Condition.
        cond: Cond,
        /// Left operand.
        ra: Reg,
    },
}

/// The immediate of [`CmpInsn::Fixed`].
pub const FIXED_IMMEDIATE: i32 = -32769;

pub(super) fn decode(enc: Enc, base: &str, ops: &[Operand]) -> Option<CmpInsn> {
    let rest = base.strip_prefix("sf")?;
    match ops {
        [Operand::Reg(ra)] => {
            let cond = Cond::from_name(rest.strip_suffix("i_minus32769")?)?;
            Some(CmpInsn::Fixed { cond, ra: *ra })
        }
        [Operand::Reg(ra), Operand::Reg(rb)] => {
            Some(CmpInsn::Rr { enc, cond: Cond::from_name(rest)?, ra: *ra, rb: *rb })
        }
        [Operand::Reg(ra), Operand::Imm(imm)] => {
            Some(CmpInsn::Ri { enc, cond: Cond::from_name(rest.strip_suffix('i')?)?, ra: *ra, imm: *imm })
        }
        _ => None,
    }
}

impl CmpInsn {
    /// The encoding.
    #[must_use]
    pub fn enc(&self) -> Enc {
        match self {
            Self::Rr { enc, .. } | Self::Ri { enc, .. } => *enc,
            Self::Fixed { .. } => Enc::Short,
        }
    }

    /// The vendor mnemonic.
    #[must_use]
    pub fn mnemonic(&self) -> String {
        let p = self.enc().prefix();
        match self {
            Self::Rr { cond, .. } => format!("{p}.sf{}", cond.name()),
            Self::Ri { cond, .. } => format!("{p}.sf{}i", cond.name()),
            Self::Fixed { cond, .. } => format!("{p}.sf{}i_minus32769", cond.name()),
        }
    }

    /// The printed operands.
    #[must_use]
    pub fn operands(&self) -> Vec<Operand> {
        match self {
            Self::Rr { ra, rb, .. } => vec![Operand::Reg(*ra), Operand::Reg(*rb)],
            Self::Ri { ra, imm, .. } => vec![Operand::Reg(*ra), Operand::Imm(*imm)],
            Self::Fixed { ra, .. } => vec![Operand::Reg(*ra)],
        }
    }
}
