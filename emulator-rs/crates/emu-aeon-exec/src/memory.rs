//! What the executor needs from memory: instruction fetch, loads and stores.
//!
//! The executor is written against this trait, not against a concrete bus, so the same core runs on a bare
//! [`emu_bus::Bus`] (unit tests, the instruction differential) and on the full [`emu_bus::MemoryMap`] with its
//! XIP switch, flash window and wild-read allowance (the machine).

use emu_aeon_decode::Insn;
use emu_bus::{Bus, MemoryMap};
use emu_core::{Addr, EmuResult, Width};

/// Memory as the AEON core sees it. Data is little-endian.
pub trait CpuMemory {
    /// Loads `width` bytes at `addr`, zero extended.
    ///
    /// # Errors
    /// `BadAccess` outside every region, or whatever a register refuses.
    fn load(&mut self, addr: Addr, width: Width) -> EmuResult<u32>;

    /// Stores the low `width` bytes of `value`.
    ///
    /// # Errors
    /// `BadAccess` outside every region, `ReadOnlyStore` to flash, or whatever a register refuses.
    fn store(&mut self, addr: Addr, width: Width, value: u32) -> EmuResult<()>;

    /// Side-effect-free read of instruction bytes; register space is refused.
    ///
    /// # Errors
    /// `BadAccess` if the range is not memory.
    fn fetch(&mut self, addr: Addr, out: &mut [u8]) -> EmuResult<()>;

    /// Asked by [`crate::Cpu::step_block`] after every instruction that completes and does not leave the block: true ends
    /// the block there (`pc` is the next instruction, `icount` counts the instructions run). An observer that wants an
    /// instruction-exact stop after an access sets it; the default never stops a block.
    fn stop_after_insn(&self) -> bool {
        false
    }

    /// Asked once per block (and per single step): true if [`CpuMemory::insn_done`] is to be called. The default is off,
    /// and then the only cost is this one question per block.
    fn probes_insns(&self) -> bool {
        false
    }

    /// Called, if [`CpuMemory::probes_insns`] said so, after each instruction that completed (also one that left the
    /// block), with its address and the registers as it left them. A faulting instruction is not reported. An observer
    /// only: it cannot change the run.
    fn insn_done(&mut self, _insn: &Insn, _pc: u32, _r: &[u32; 32]) {}
}

impl CpuMemory for Bus {
    fn load(&mut self, addr: Addr, width: Width) -> EmuResult<u32> {
        self.read(addr, width)
    }

    fn store(&mut self, addr: Addr, width: Width, value: u32) -> EmuResult<()> {
        self.write(addr, width, value)
    }

    fn fetch(&mut self, addr: Addr, out: &mut [u8]) -> EmuResult<()> {
        self.read_block(addr, out)
    }
}

impl CpuMemory for MemoryMap {
    fn load(&mut self, addr: Addr, width: Width) -> EmuResult<u32> {
        self.read(addr, width)
    }

    fn store(&mut self, addr: Addr, width: Width, value: u32) -> EmuResult<()> {
        self.write(addr, width, value)
    }

    fn fetch(&mut self, addr: Addr, out: &mut [u8]) -> EmuResult<()> {
        self.read_block(addr, out)
    }
}

impl<T: CpuMemory + ?Sized> CpuMemory for &mut T {
    fn load(&mut self, addr: Addr, width: Width) -> EmuResult<u32> {
        (**self).load(addr, width)
    }

    fn store(&mut self, addr: Addr, width: Width, value: u32) -> EmuResult<()> {
        (**self).store(addr, width, value)
    }

    fn fetch(&mut self, addr: Addr, out: &mut [u8]) -> EmuResult<()> {
        (**self).fetch(addr, out)
    }

    fn stop_after_insn(&self) -> bool {
        (**self).stop_after_insn()
    }

    fn probes_insns(&self) -> bool {
        (**self).probes_insns()
    }

    fn insn_done(&mut self, insn: &Insn, pc: u32, r: &[u32; 32]) {
        (**self).insn_done(insn, pc, r);
    }
}
