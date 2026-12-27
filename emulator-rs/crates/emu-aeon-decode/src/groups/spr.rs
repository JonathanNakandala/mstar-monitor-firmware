//! Special-purpose register access (always 32-bit encodings).

use crate::insn::Enc;
use crate::operand::Operand;
use emu_core::{Reg, Spr};

/// An SPR access. `mfspr`/`mtspr` address SPR `ra + spr` [I: SLEIGH comment, "as the vendor simulator computes it"];
/// the `1` forms address `spr` directly.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum SprInsn {
    /// `rd = SPR[ra + spr]`.
    Mfspr {
        /// Destination.
        rd: Reg,
        /// Base register added to `spr`.
        ra: Reg,
        /// The 12-bit constant.
        spr: Spr,
    },
    /// `SPR[ra + spr] = rb`.
    Mtspr {
        /// Base register added to `spr`.
        ra: Reg,
        /// Source.
        rb: Reg,
        /// The 12-bit constant.
        spr: Spr,
    },
    /// `rd = SPR[spr]`.
    Mfspr1 {
        /// Destination.
        rd: Reg,
        /// The 16-bit SPR number.
        spr: Spr,
    },
    /// `SPR[spr] = rb`.
    Mtspr1 {
        /// Source.
        rb: Reg,
        /// The 16-bit SPR number.
        spr: Spr,
    },
}

pub(super) fn decode(enc: Enc, base: &str, ops: &[Operand]) -> Option<SprInsn> {
    use Operand::{Imm, Reg};
    if enc != Enc::Long {
        return None;
    }
    let spr = |v: i32| u16::try_from(v).ok().map(Spr);
    match (base, ops) {
        ("mfspr", [Reg(rd), Reg(ra), Imm(n)]) => Some(SprInsn::Mfspr { rd: *rd, ra: *ra, spr: spr(*n)? }),
        ("mtspr", [Reg(ra), Reg(rb), Imm(n)]) => Some(SprInsn::Mtspr { ra: *ra, rb: *rb, spr: spr(*n)? }),
        ("mfspr1", [Reg(rd), Imm(n)]) => Some(SprInsn::Mfspr1 { rd: *rd, spr: spr(*n)? }),
        ("mtspr1", [Reg(rb), Imm(n)]) => Some(SprInsn::Mtspr1 { rb: *rb, spr: spr(*n)? }),
        _ => None,
    }
}

impl SprInsn {
    /// The vendor mnemonic.
    #[must_use]
    pub fn mnemonic(&self) -> String {
        let base = match self {
            Self::Mfspr { .. } => "mfspr",
            Self::Mtspr { .. } => "mtspr",
            Self::Mfspr1 { .. } => "mfspr1",
            Self::Mtspr1 { .. } => "mtspr1",
        };
        format!("bg.{base}")
    }

    /// The printed operands.
    #[must_use]
    pub fn operands(&self) -> Vec<Operand> {
        let n = |s: &Spr| Operand::Imm(i32::from(s.0));
        match self {
            Self::Mfspr { rd, ra, spr } => vec![Operand::Reg(*rd), Operand::Reg(*ra), n(spr)],
            Self::Mtspr { ra, rb, spr } => vec![Operand::Reg(*ra), Operand::Reg(*rb), n(spr)],
            Self::Mfspr1 { rd, spr } => vec![Operand::Reg(*rd), n(spr)],
            Self::Mtspr1 { rb, spr } => vec![Operand::Reg(*rb), n(spr)],
        }
    }
}
