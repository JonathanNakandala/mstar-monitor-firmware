//! One file per instruction group (mirroring `emu-aeon-decode`'s groups), each with an `exec` function.
//!
//! Semantics are those of the reference emulator: the SLEIGH p-code of `ghidra-aeon/.../aeon_ORBIS32.sinc` run through
//! `translate.py`, plus its four hand-written overrides. Every deviation from the SLEIGH reading is noted in the
//! group file.

pub(crate) mod alu;
pub(crate) mod alu_imm;
pub(crate) mod branch;
pub(crate) mod cache;
pub(crate) mod cmp;
pub(crate) mod ext_vendor;
pub(crate) mod mem;
pub(crate) mod spr;
pub(crate) mod sys;

use crate::Cpu;
use crate::traps::DIV_ZERO;
use emu_core::{Addr, EmuError, EmuResult};

/// What an executed instruction does to the program counter.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Flow {
    /// Fall through to the next instruction.
    Next,
    /// Continue at this address (a taken branch, a jump, a return from exception).
    Jump(u32),
}

/// The error for a form the reference emulator has no semantics for (`UnknownInstruction`). `raw` is the instruction's
/// first four bytes, big-endian, as the decoder reports them.
pub(crate) fn unknown(pc: u32, raw: u32) -> EmuError {
    EmuError::UnknownInstruction { pc: Addr::new(pc), raw }
}

/// A divide with a zero divisor at `pc` (an instruction of `len` bytes). With `TrapConfig::div_zero` on it enters vector
/// 2 and continues at the handler (rD, F and CY untouched, EEAR the divide's address [I]); otherwise the run stops with `Stuck`, as before.
pub(crate) fn divide_by_zero(cpu: &mut Cpu, pc: u32, len: u32) -> EmuResult<Flow> {
    crate::sink::fault(&cpu.exec_tag, pc, "div0", 0);
    if cpu.traps.div_zero {
        return Ok(Flow::Jump(cpu.enter(DIV_ZERO, pc, len, Some(pc))));
    }
    Err(EmuError::Stuck(format!("division by zero at {pc:#010x}")))
}
