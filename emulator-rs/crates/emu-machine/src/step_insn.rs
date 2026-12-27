//! One instruction at a time: the single step of a debugger, honouring the machine's hooks.
//!
//! The Python gdb target single-stepped with `Cpu.run(limit=0)` and the block limit forced to 1. That is one pass of the
//! run loop: the tick event if one is due, the hook at `pc` (a stand-in redirects, and the pass then goes on at the
//! target, with the hook there), then one block of one instruction. [`Machine::step_insn`] is exactly that pass. The
//! stand-in therefore counts with the instruction that follows it; before this, a step from a stand-in
//! address could run on through a whole block at the redirect target.

use crate::machine::Machine;
use emu_aeon_exec::HookAction;
use emu_core::{EmuError, EmuResult};

/// Redirects followed in one step before giving up.
const MAX_REDIRECTS: usize = 64;

impl Machine {
    /// Runs one pass of the run loop with a block limit of 1: the due tick event, the hook(s) at `pc`, one instruction.
    /// Observers see the instruction like any other (a stop watch that matches sets [`Machine::watch_stop`]). Returns
    /// `true` when the instruction ran and `false` when a hook asked to stop the run (a caller breakpoint) before it.
    ///
    /// `icount` and `pc` move as one instruction of [`emu_aeon_exec::Cpu::step`] moves them (a trap entry counts as the
    /// instruction); the executed set is not extended by a single step.
    ///
    /// # Errors
    /// Whatever the tick handler, a hook or the instruction returns (the error leaves `pc` where the core leaves it);
    /// `Stuck` for more than 64 redirects in a row.
    pub fn step_insn(&mut self) -> EmuResult<bool> {
        self.obs.stopped = None;
        for _ in 0..MAX_REDIRECTS {
            self.pass_top()?;
            let pc = self.cpu.pc;
            match self.cpu.run_hook(&mut self.map, pc)? {
                Some(HookAction::Stop) => return Ok(false),
                Some(HookAction::Goto(next)) if next != pc => self.cpu.pc = next,
                _ => return self.step_observed_with(true).map(|()| true),
            }
        }
        Err(EmuError::Stuck(format!("more than {MAX_REDIRECTS} hook redirects in one step; pc {:#x}", self.cpu.pc)))
    }
}
