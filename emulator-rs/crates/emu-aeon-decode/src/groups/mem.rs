//! Loads and stores.

use crate::insn::Enc;
use crate::operand::Operand;
use emu_core::{Reg, Width};

/// A load or store. Addresses are `ra + off` (byte displacement, already scaled).
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum MemInsn {
    /// `rd = mem[ra + off]`, `lbz lbs lhz lhs lwz`.
    Load {
        /// Encoding.
        enc: Enc,
        /// Access width.
        width: Width,
        /// Sign extend (`lbs`, `lhs`); always false for words.
        signed: bool,
        /// Destination.
        rd: Reg,
        /// Base register.
        ra: Reg,
        /// Displacement.
        off: i32,
    },
    /// `mem[ra + off] = rb`, `sb sh sw` (halfword stores the low 16 bits [I: SLEIGH stores `rD[16,16]`, the low half]).
    Store {
        /// Encoding.
        enc: Enc,
        /// Access width.
        width: Width,
        /// Base register.
        ra: Reg,
        /// Displacement.
        off: i32,
        /// Source.
        rb: Reg,
    },
    /// `pclwz off(ra)`: a word load relative to the program counter whose destination the vendor syntax omits [U].
    Pclwz {
        /// Encoding.
        enc: Enc,
        /// Base register.
        ra: Reg,
        /// Displacement.
        off: i32,
    },
}

fn load_shape(base: &str) -> Option<(Width, bool)> {
    match base {
        "lbz" => Some((Width::Byte, false)),
        "lbs" => Some((Width::Byte, true)),
        "lhz" => Some((Width::Half, false)),
        "lhs" => Some((Width::Half, true)),
        "lwz" => Some((Width::Word, false)),
        _ => None,
    }
}

fn store_width(base: &str) -> Option<Width> {
    match base {
        "sb" => Some(Width::Byte),
        "sh" => Some(Width::Half),
        "sw" => Some(Width::Word),
        _ => None,
    }
}

pub(super) fn decode(enc: Enc, base: &str, ops: &[Operand]) -> Option<MemInsn> {
    match ops {
        [Operand::Reg(rd), Operand::Mem { off, base: ra }] => {
            let (width, signed) = load_shape(base)?;
            Some(MemInsn::Load { enc, width, signed, rd: *rd, ra: *ra, off: *off })
        }
        [Operand::Mem { off, base: ra }, Operand::Reg(rb)] => {
            Some(MemInsn::Store { enc, width: store_width(base)?, ra: *ra, off: *off, rb: *rb })
        }
        [Operand::Mem { off, base: ra }] if base == "pclwz" => Some(MemInsn::Pclwz { enc, ra: *ra, off: *off }),
        _ => None,
    }
}

impl MemInsn {
    /// The encoding.
    #[must_use]
    pub fn enc(&self) -> Enc {
        match self {
            Self::Load { enc, .. } | Self::Store { enc, .. } | Self::Pclwz { enc, .. } => *enc,
        }
    }

    /// The vendor mnemonic.
    #[must_use]
    pub fn mnemonic(&self) -> String {
        let base = match self {
            Self::Load { width: Width::Byte, signed, .. } => {
                if *signed {
                    "lbs"
                } else {
                    "lbz"
                }
            }
            Self::Load { width: Width::Half, signed, .. } => {
                if *signed {
                    "lhs"
                } else {
                    "lhz"
                }
            }
            Self::Load { width: Width::Word, .. } => "lwz",
            Self::Store { width: Width::Byte, .. } => "sb",
            Self::Store { width: Width::Half, .. } => "sh",
            Self::Store { width: Width::Word, .. } => "sw",
            Self::Pclwz { .. } => "pclwz",
        };
        format!("{}.{base}", self.enc().prefix())
    }

    /// The printed operands.
    #[must_use]
    pub fn operands(&self) -> Vec<Operand> {
        match self {
            Self::Load { rd, ra, off, .. } => vec![Operand::Reg(*rd), Operand::Mem { off: *off, base: *ra }],
            Self::Store { ra, off, rb, .. } => vec![Operand::Mem { off: *off, base: *ra }, Operand::Reg(*rb)],
            Self::Pclwz { ra, off, .. } => vec![Operand::Mem { off: *off, base: *ra }],
        }
    }
}
