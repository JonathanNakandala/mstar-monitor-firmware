//! Which decoded forms the model has semantics for.
//!
//! The reference emulator executes what its SLEIGH module gives p-code for (plus four overrides); everything else is
//! `UnknownInstruction` at translation time. The typed groups of `emu-aeon-decode` cover the same set; the forms below
//! are typed but have no semantics in Python, and the Rust core refuses them identically, except `ei` and `di`
//! (modelled from the vendor simulator).

use emu_aeon_decode::{AluInsn, AluRrOp, Insn, MemInsn, SysInsn, SysOp};

/// True if [`Insn`] has an executable meaning in the model; `ext` is `Quirks::ext_insn` (vendor extension forms).
#[must_use]
pub fn has_semantics(insn: &Insn, ext: bool) -> bool {
    if ext && crate::groups::ext_vendor::handles(insn) {
        return true;
    }
    match insn {
        Insn::Alu(AluInsn::Rr { op: AluRrOp::Fl1, .. })
        | Insn::Mem(MemInsn::Pclwz { .. })
        | Insn::Sys(SysInsn::Trap { .. })
        | Insn::Ext(_)
        | Insn::Unknown { .. } => false,
        Insn::Sys(SysInsn::Op(op)) => matches!(op, SysOp::Rfe | SysOp::Ei | SysOp::Di),
        _ => true,
    }
}
