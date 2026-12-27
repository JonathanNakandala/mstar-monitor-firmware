//! AEON R2 instruction decoder: raw bytes to a typed [`Insn`].
//!
//! Instruction bytes are big-endian bit strings of 16, 24 or 32 bits [C]. The decoder is table driven: the vendor's
//! 508 opcode forms (generated rows in `tables/`, whose header says where they come from) select a form by bit pattern,
//! a generic operand list is extracted from it, and the group modules in `groups/` turn the core forms into typed variants (`AluInsn`, `MemInsn`, ...) and
//! leave the rest as [`ExtInsn`] with the vendor name. Printing follows the vendor disassembler, so the text of every
//! instruction of the application listing is reproduced exactly.
//!
//! Undecodable bytes are [`Insn::Unknown`] (never an error, never a panic); only a buffer too short for the instruction
//! its first byte announces is an error.

mod alias;
#[cfg(test)]
mod differential;
mod form;
mod groups;
mod index;
mod insn;
mod macros;
mod operand;
mod raw;
#[cfg(test)]
mod reference;
mod regs;
mod spec;
mod tables;

pub use alias::{ORACLE_TO_VENDOR, REPO_TO_VENDOR, from_oracle, to_vendor, vendor_text};
pub use groups::{
    AluImmOp, AluInsn, AluOp, AluRiOp, AluRrOp, BranchInsn, CacheInsn, CacheOp, CmpInsn, Cond, ExtInsn,
    FIXED_IMMEDIATE, LineOp, MemInsn, SprInsn, Src, SysInsn, SysOp,
};
pub use insn::{Enc, Insn};
pub use operand::Operand;
pub use raw::{Matched, length_class, match_form};
pub use regs::{MemUse, RegUse, reg_use};

use emu_core::{Addr, EmuError, EmuResult};

/// Decodes the instruction at `pc` from the start of `bytes`. Returns the instruction and its length in bytes.
///
/// Give at least four bytes where available; the longest encoding is four.
///
/// # Errors
/// Only a buffer too short for the instruction announced by its first byte (including an empty buffer) is an error;
/// undecodable bytes are [`Insn::Unknown`], which has length 1.
pub fn decode(pc: Addr, bytes: &[u8]) -> EmuResult<(Insn, usize)> {
    match form::find(bytes) {
        form::Found::Hit(f, word) => Ok((f.insn(word, pc)?, f.len)),
        form::Found::Short => {
            Err(EmuError::InvalidArgument(format!("{} bytes at {pc} are too few for the instruction", bytes.len())))
        }
        form::Found::Miss => {
            let raw = (0..4).fold(0u32, |acc, i| acc << 8 | u32::from(bytes.get(i).copied().unwrap_or(0)));
            Ok((Insn::Unknown { raw }, 1))
        }
    }
}

/// The generated opcode rows as `(vendor name, bit pattern, operand spec)`, in table order (see `form.rs` for the
/// pattern characters). Read-only access for the tools that generate instructions from the tables.
pub fn form_rows() -> impl Iterator<Item = (&'static str, &'static str, &'static str)> {
    tables::ALL.iter().flat_map(|rows| rows.iter().copied())
}
