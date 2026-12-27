//! Compares: `F = ra <cond> rb`. Signed conditions compare as `i32`, unsigned as `u32`; immediates are sign extended
//! to 32 bits first, so an unsigned compare against a negative immediate uses its 32-bit pattern [C: SLEIGH sizes].

use super::Flow;
use crate::Cpu;
use crate::flags::F;
use crate::word::Word;
use emu_aeon_decode::{CmpInsn, Cond, FIXED_IMMEDIATE};

/// Whether `a <cond> b` (pure: works over any [`Word`]).
pub fn holds<W: Word>(cond: Cond, a: W, b: W) -> W::Bit {
    match cond {
        Cond::Eq => a.eq(b),
        Cond::Ne => W::bit_not(a.eq(b)),
        Cond::Les => W::bit_not(b.lts(a)),
        Cond::Leu => W::bit_not(b.ltu(a)),
        Cond::Gts => b.lts(a),
        Cond::Gtu => b.ltu(a),
    }
}

/// Executes a `Cmp` instruction.
pub(crate) fn exec(cpu: &mut Cpu, insn: &CmpInsn) -> Flow {
    let (cond, a, b) = match insn {
        CmpInsn::Rr { cond, ra, rb, .. } => (*cond, cpu.reg(*ra), cpu.reg(*rb)),
        CmpInsn::Ri { cond, ra, imm, .. } => (*cond, cpu.reg(*ra), *imm as u32),
        // [I] from the vendor name `bt.sf<cond>i_minus32769`; the Python SLEIGH module has no 16-bit compare at all.
        CmpInsn::Fixed { cond, ra } => (*cond, cpu.reg(*ra), FIXED_IMMEDIATE as u32),
    };
    cpu.set_flag(F, holds(cond, a, b));
    Flow::Next
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signed_and_unsigned_conditions_differ_on_the_sign_bit() {
        assert!(holds(Cond::Gtu, 0xffff_ffff, 1) && !holds(Cond::Gts, 0xffff_ffff, 1));
        assert!(holds(Cond::Les, 0xffff_ffff, 1) && !holds(Cond::Leu, 0xffff_ffff, 1));
        assert!(holds(Cond::Eq, 5, 5) && holds(Cond::Ne, 5, 6));
    }
}
