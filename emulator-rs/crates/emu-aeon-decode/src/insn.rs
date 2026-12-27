//! The decoded instruction type. One variant per instruction group, each group an enum in `groups/`.

use crate::groups::{AluInsn, BranchInsn, CacheInsn, CmpInsn, ExtInsn, MemInsn, SprInsn, SysInsn};
use crate::operand::{Operand, render};
use std::fmt;

/// The three encodings of AEON R2 [C: the listing's mnemonic prefixes and address steps].
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Enc {
    /// 16 bits, vendor prefix `bt.`.
    Short,
    /// 24 bits, vendor prefix `bn.`.
    Medium,
    /// 32 bits, vendor prefix `bg.`.
    Long,
}

impl Enc {
    /// Length in bytes.
    #[must_use]
    pub const fn bytes(self) -> usize {
        match self {
            Self::Short => 2,
            Self::Medium => 3,
            Self::Long => 4,
        }
    }

    /// The vendor mnemonic prefix, without the dot.
    #[must_use]
    pub const fn prefix(self) -> &'static str {
        match self {
            Self::Short => "bt",
            Self::Medium => "bn",
            Self::Long => "bg",
        }
    }

    /// The encoding for a vendor prefix (`bt`, `bn`, `bg`); `None` for others such as `mv`.
    #[must_use]
    pub fn from_prefix(prefix: &str) -> Option<Self> {
        match prefix {
            "bt" => Some(Self::Short),
            "bn" => Some(Self::Medium),
            "bg" => Some(Self::Long),
            _ => None,
        }
    }
}

/// A decoded AEON R2 instruction.
///
/// Every operand is typed and already extended and scaled: immediates are `i32` (unsigned fields are zero extended),
/// branch and jump targets are absolute addresses (instruction address plus the encoded offset), memory displacements
/// are byte displacements. Forms the core group enums do not model (DSP, accumulator, float, video, stack-frame
/// helpers ...) are [`Insn::Ext`], carrying the vendor name and the generic operand list; the executor decides what
/// to do with them.
#[derive(Clone, Debug, PartialEq, Eq)]
#[non_exhaustive]
pub enum Insn {
    /// Integer arithmetic, logic, shifts, moves.
    Alu(AluInsn),
    /// Compares that set the flag.
    Cmp(CmpInsn),
    /// Loads and stores.
    Mem(MemInsn),
    /// Jumps and branches.
    Branch(BranchInsn),
    /// Special-purpose register access.
    Spr(SprInsn),
    /// Traps, nops, returns from exception, interrupt enables, syncs.
    Sys(SysInsn),
    /// Cache maintenance.
    Cache(CacheInsn),
    /// A vendor form without a typed variant.
    Ext(ExtInsn),
    /// Bytes no form matches. The vendor disassembler consumes one byte and prints `.word 0xNN` [C], so
    /// [`Insn::len`] is 1; `raw` holds the first four bytes at the address, big-endian (missing bytes are zero).
    Unknown {
        /// The first four bytes, big-endian.
        raw: u32,
    },
}

impl Insn {
    /// Length in bytes (1 for [`Insn::Unknown`]).
    #[must_use]
    pub fn len(&self) -> usize {
        match self {
            Self::Alu(i) => i.enc().bytes(),
            Self::Cmp(i) => i.enc().bytes(),
            Self::Mem(i) => i.enc().bytes(),
            Self::Branch(i) => i.enc().bytes(),
            Self::Spr(_) | Self::Cache(_) => Enc::Long.bytes(),
            Self::Sys(i) => i.enc().bytes(),
            Self::Ext(i) => i.len(),
            Self::Unknown { .. } => 1,
        }
    }

    /// Never true; an instruction has at least one byte. Present for the `len` convention.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        false
    }

    /// The vendor mnemonic, for example `bn.addi`.
    #[must_use]
    pub fn mnemonic(&self) -> String {
        match self {
            Self::Alu(i) => i.mnemonic(),
            Self::Cmp(i) => i.mnemonic(),
            Self::Mem(i) => i.mnemonic(),
            Self::Branch(i) => i.mnemonic(),
            Self::Spr(i) => i.mnemonic(),
            Self::Sys(i) => i.mnemonic(),
            Self::Cache(i) => i.mnemonic(),
            Self::Ext(i) => i.name().to_owned(),
            Self::Unknown { .. } => ".word".to_owned(),
        }
    }

    /// The printed operands, in vendor order.
    #[must_use]
    pub fn operands(&self) -> Vec<Operand> {
        match self {
            Self::Alu(i) => i.operands(),
            Self::Cmp(i) => i.operands(),
            Self::Mem(i) => i.operands(),
            Self::Branch(i) => i.operands(),
            Self::Spr(i) => i.operands(),
            Self::Sys(i) => i.operands(),
            Self::Cache(i) => i.operands(),
            Self::Ext(i) => i.operands().to_vec(),
            Self::Unknown { .. } => Vec::new(),
        }
    }
}

impl fmt::Display for Insn {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Unknown { raw } => write!(f, ".word {:#04x}", raw >> 24),
            _ => f.write_str(&render(&self.mnemonic(), &self.operands())),
        }
    }
}
