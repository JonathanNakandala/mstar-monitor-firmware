//! AEON R2 executor: registers, flags, SPRs, traps, hooks and the run loop.
//!
//! Semantics are those of the reference emulator, which was the reference: the SLEIGH p-code
//! of `ghidra-aeon/data/languages/aeon_ORBIS32.sinc` run through `translate.py`, its four hand-written overrides, and the
//! few forms it has no semantics for refused with `UnknownInstruction`. Instructions come from [`emu_aeon_decode`]
//! (typed `Insn`); one file per group in `groups/`.
//!
//! Three levels of running:
//!
//! * [`Cpu::step`]: exactly one instruction, nothing else;
//! * [`Cpu::step_block`]: one whole block (up to 64 instructions, split at hooks and unconditional jumps), so that
//!   `icount`, `executed_len` and tick timing equal Python's;
//! * [`Cpu::run_until`]: the Python `Cpu.run` loop with events, stop addresses, hooks and an instruction budget.
//!
//! Memory is anything implementing [`CpuMemory`]: a bare [`emu_bus::Bus`] or the full [`emu_bus::MemoryMap`].
//! Evidence tags in docs: [C] confirmed, [I] inferred, [U] unknown.

mod block;
mod cache;
mod classify;
mod cpu;
mod decode_cache;
pub mod flags;
mod groups;
mod hooks;
mod memory;
mod quirks;
mod run;
mod semantics;
mod sink;
pub mod spr;
mod sr;
mod step;
pub mod tick;
mod traps;
pub mod word;

pub use block::BLOCK_LIMIT;
pub use cpu::{Cpu, CpuState, RESET_PC};
pub use hooks::{EventFn, Hook, HookAction};
pub use memory::CpuMemory;
pub use quirks::Quirks;
pub use semantics::has_semantics;
pub use spr::{SPR_TABLE, SprFile};
/// The pure, word-generic cores of the ALU and compare groups (the executor calls these).
pub mod pure {
    pub use crate::groups::alu::{alu, alu_ri, alu_rr};
    pub use crate::groups::alu_imm::alu_imm;
    pub use crate::groups::cmp::holds;
}
pub use traps::{
    ALIGNMENT, BUS_ERROR, DIV_ZERO, ILLEGAL, SR_EXCEPTION_CLEARS, TICK, TrapConfig, VECTOR_BASE, VECTOR_STRIDE,
};
