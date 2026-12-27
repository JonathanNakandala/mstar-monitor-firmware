//! Follows the exception entries of the start-up code to the routine each hands over to.

use emu_aeon_decode::{BranchInsn, Insn, MemInsn, decode, reg_use};
use emu_core::Addr;

use super::StartUp;
use crate::program::{Flow, flow};
use crate::state::Regs;

/// Bytes between two entries.
const STRIDE: usize = 0x100;
/// An entry saves at least this many registers on the stack before it hands over.
const SAVED: usize = 8;
const LONGEST: usize = 200;

/// Where an entry hands over to.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Handed {
    /// To the routine at this run-time address.
    To(u32),
    /// To the routine whose address is in this word of memory.
    Through(u32),
}

/// The routine of exception `number`, if there is an entry that saves registers and hands over.
pub(crate) fn follow(start_up: StartUp, number: usize) -> Option<Handed> {
    let mut at = number * STRIDE;
    let mut regs = Regs::with_zero();
    let mut loaded: [Option<u32>; 32] = [None; 32];
    let mut saved = 0;
    for _ in 0..LONGEST {
        let pc = start_up.base.checked_add(u32::try_from(at).ok()?)?;
        let (insn, len) = decode(Addr::new(pc), start_up.code.get(at..)?).ok()?;
        if matches!(insn, Insn::Unknown { .. }) {
            return None;
        }
        let used = reg_use(&insn);
        saved += usize::from(used.mem.is_some_and(|m| m.write && m.base == 1));
        if let Insn::Mem(MemInsn::Load { rd, ra, off, .. }) = &insn {
            let address = regs.get(ra.index()).map(|v| v.wrapping_add_signed(*off));
            if let Some(slot) = loaded.get_mut(rd.index()) {
                *slot = address;
            }
        } else {
            for r in used.writes {
                if let Some(slot) = loaded.get_mut(usize::from(r)) {
                    *slot = None;
                }
            }
        }
        regs.step(&insn);
        match flow(&insn) {
            Flow::Jump(to) if saved < SAVED => {
                // Common code that saves the registers, still in the start-up code.
                at = to.checked_sub(start_up.base)? as usize;
            }
            Flow::Jump(to) | Flow::Call(to) => return (saved >= SAVED).then_some(Handed::To(to)),
            Flow::JumpReg | Flow::CallReg => {
                let Insn::Branch(BranchInsn::JumpReg { ra, .. }) = &insn else { return None };
                let found = regs
                    .get(ra.index())
                    .map(Handed::To)
                    .or_else(|| loaded.get(ra.index()).copied().flatten().map(Handed::Through));
                return found.filter(|_| saved >= SAVED);
            }
            Flow::Return => return None,
            Flow::Next | Flow::Branch(_) => at += len,
        }
    }
    None
}
