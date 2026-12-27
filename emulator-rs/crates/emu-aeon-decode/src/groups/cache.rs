//! Cache maintenance (32-bit encodings). The reference emulator treats these as no-ops (SLEIGH bodies are empty) [C].

use crate::insn::Enc;
use crate::macros::named_enum;
use crate::operand::Operand;
use emu_core::Reg;

named_enum! {
    /// Range operations on `off(ra)`.
    pub enum CacheOp {
        Prefetch = "prefetch", Flush = "flush", Invalidate = "invalidate", FlushInvalidate = "flush_invalidate",
    }
}

named_enum! {
    /// Per-line operations on `off(ra)` with a 2-bit way/level field.
    pub enum LineOp {
        Flush = "flush_line", Invalidate = "invalidate_line", FlushInvalidate = "flush_invalidate_line",
    }
}

/// A cache instruction.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum CacheInsn {
    /// `prefetch`, `flush`, `invalidate`, `flush_invalidate` of `off(ra)`.
    Range {
        /// Operation.
        op: CacheOp,
        /// Base register.
        ra: Reg,
        /// Displacement.
        off: i32,
    },
    /// The `_line` forms with their extra 2-bit field `sel`.
    Line {
        /// Operation.
        op: LineOp,
        /// Base register.
        ra: Reg,
        /// Displacement.
        off: i32,
        /// The extra field.
        sel: u32,
    },
    /// `syncwritebuffer`.
    SyncWriteBuffer,
}

pub(super) fn decode(enc: Enc, base: &str, ops: &[Operand]) -> Option<CacheInsn> {
    if enc != Enc::Long {
        return None;
    }
    match ops {
        [] if base == "syncwritebuffer" => Some(CacheInsn::SyncWriteBuffer),
        [Operand::Mem { off, base: ra }] => {
            Some(CacheInsn::Range { op: CacheOp::from_name(base)?, ra: *ra, off: *off })
        }
        [Operand::Mem { off, base: ra }, Operand::Imm(sel)] => {
            Some(CacheInsn::Line { op: LineOp::from_name(base)?, ra: *ra, off: *off, sel: sel.cast_unsigned() })
        }
        _ => None,
    }
}

impl CacheInsn {
    /// The vendor mnemonic.
    #[must_use]
    pub fn mnemonic(&self) -> String {
        let base = match self {
            Self::Range { op, .. } => op.name(),
            Self::Line { op, .. } => op.name(),
            Self::SyncWriteBuffer => "syncwritebuffer",
        };
        format!("bg.{base}")
    }

    /// The printed operands.
    #[must_use]
    pub fn operands(&self) -> Vec<Operand> {
        match self {
            Self::Range { ra, off, .. } => vec![Operand::Mem { off: *off, base: *ra }],
            Self::Line { ra, off, sel, .. } => {
                vec![Operand::Mem { off: *off, base: *ra }, Operand::Imm(sel.cast_signed())]
            }
            Self::SyncWriteBuffer => Vec::new(),
        }
    }
}
