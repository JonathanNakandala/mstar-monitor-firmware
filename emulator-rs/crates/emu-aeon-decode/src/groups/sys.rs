//! Traps, nops, exception return, interrupt enables and synchronisation.

use crate::insn::Enc;
use crate::macros::named_enum;
use crate::operand::Operand;

named_enum! {
    /// 16-bit operations without operands.
    pub enum SysOp {
        Rfe = "rfe", Ei = "ei", Di = "di", Sys = "sys", Wait = "wait", Synci = "synci", Syncd = "syncd",
        Syncp = "syncp", Return = "return", Dm = "dm", Em = "em",
    }
}

/// A system instruction.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum SysInsn {
    /// `bt.trap code`.
    Trap {
        /// The 4-bit trap number.
        code: u32,
    },
    /// `bt.nop code` / `bn.nop code`: a no-operation carrying an unsigned field (`bn.nop 0` is also the padding word).
    Nop {
        /// Encoding.
        enc: Enc,
        /// The field.
        code: u32,
    },
    /// An operand-free 16-bit operation.
    Op(SysOp),
}

pub(super) fn decode(enc: Enc, base: &str, ops: &[Operand]) -> Option<SysInsn> {
    match (base, ops) {
        ("trap", [Operand::Imm(c)]) if enc == Enc::Short => Some(SysInsn::Trap { code: c.cast_unsigned() }),
        ("nop", [Operand::Imm(c)]) => Some(SysInsn::Nop { enc, code: c.cast_unsigned() }),
        (_, []) if enc == Enc::Short => SysOp::from_name(base).map(SysInsn::Op),
        _ => None,
    }
}

impl SysInsn {
    /// The encoding.
    #[must_use]
    pub fn enc(&self) -> Enc {
        match self {
            Self::Nop { enc, .. } => *enc,
            Self::Trap { .. } | Self::Op(_) => Enc::Short,
        }
    }

    /// The vendor mnemonic.
    #[must_use]
    pub fn mnemonic(&self) -> String {
        let base = match self {
            Self::Trap { .. } => "trap",
            Self::Nop { .. } => "nop",
            Self::Op(op) => op.name(),
        };
        format!("{}.{base}", self.enc().prefix())
    }

    /// The printed operands.
    #[must_use]
    pub fn operands(&self) -> Vec<Operand> {
        match self {
            Self::Trap { code } | Self::Nop { code, .. } => vec![Operand::Imm(code.cast_signed())],
            Self::Op(_) => Vec::new(),
        }
    }
}
