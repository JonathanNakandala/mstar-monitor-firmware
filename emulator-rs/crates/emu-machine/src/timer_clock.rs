//! Keeps the timer's clock equal to the number of instructions run: a memory wrapper that counts every
//! completed instruction. It observes only; loads, stores and the run are those of the wrapped memory.

use emu_aeon_decode::Insn;
use emu_aeon_exec::CpuMemory;
use emu_core::{Addr, EmuResult, Width};
use emu_devices::timer_block::TimerClock;
use std::cell::Cell;
use std::rc::Rc;

/// `inner` with an instruction-exact virtual clock. The clock is set to `cpu.icount` before a run.
pub(crate) struct Clocked<'a> {
    /// The memory the core runs on.
    pub(crate) inner: &'a mut dyn CpuMemory,
    /// Advanced by one per completed instruction.
    pub(crate) clock: TimerClock,
    /// The block ends once the clock reaches this (the watchdog; `u64::MAX` without one).
    pub(crate) deadline: Rc<Cell<u64>>,
}

impl CpuMemory for Clocked<'_> {
    fn load(&mut self, addr: Addr, width: Width) -> EmuResult<u32> {
        self.inner.load(addr, width)
    }

    fn store(&mut self, addr: Addr, width: Width, value: u32) -> EmuResult<()> {
        self.inner.store(addr, width, value)
    }

    fn fetch(&mut self, addr: Addr, out: &mut [u8]) -> EmuResult<()> {
        self.inner.fetch(addr, out)
    }

    fn stop_after_insn(&self) -> bool {
        self.inner.stop_after_insn() || self.clock.get() >= self.deadline.get()
    }

    fn probes_insns(&self) -> bool {
        true
    }

    fn insn_done(&mut self, insn: &Insn, pc: u32, r: &[u32; 32]) {
        self.clock.set(self.clock.get() + 1);
        if self.inner.probes_insns() {
            self.inner.insn_done(insn, pc, r);
        }
    }
}
