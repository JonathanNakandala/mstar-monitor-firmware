//! Classification of decoded instructions: what ends a Python block, which forms are "unused" (vector 7) and which have
//! no semantics at all. These mirror `translate.ends_block`, `translate.is_unused_form` and the `UnknownInstruction`
//! cases of `translate.compile_block`.

use emu_aeon_decode::{BranchInsn, Insn, SysInsn, SysOp};

/// Whether control never falls through to the next instruction, so a Python block ends after it (`ends_block`):
/// unconditional jumps and calls, and `rfe`. Conditional branches do not end a block.
pub(crate) fn ends_block(insn: &Insn) -> bool {
    matches!(
        insn,
        Insn::Branch(BranchInsn::Jump { .. } | BranchInsn::JumpReg { .. }) | Insn::Sys(SysInsn::Op(SysOp::Rfe))
    )
}

/// The decoder's "opcode no AEON form uses": what the chip is expected to take vector 7 for.
pub(crate) fn is_unused_form(insn: &Insn) -> bool {
    matches!(insn, Insn::Unknown { .. })
}

/// The length the Python SLEIGH decoder gives an unused form, from the first byte's top three bits: 24 bits for 0 to 3,
/// 16 for 4, 32 for 5 to 7. (The vendor `.word` view is one byte; the exception entry wants the instruction length.)
pub(crate) fn unused_len(raw: u32) -> u32 {
    match raw >> 29 {
        0..=3 => 3,
        4 => 2,
        _ => 4,
    }
}
