//! [`Observed`]: the memory the core runs on while an observer is installed.

use super::Observers;
use emu_aeon_decode::Insn;
use emu_aeon_exec::CpuMemory;
use emu_bus::MemoryMap;
use emu_core::{Addr, EmuError, EmuResult, Width};

/// The memory the core sees while observers are installed.
pub(crate) struct Observed<'a> {
    pub(crate) map: &'a mut MemoryMap,
    pub(crate) obs: &'a mut Observers,
}

impl CpuMemory for Observed<'_> {
    fn load(&mut self, addr: Addr, width: Width) -> EmuResult<u32> {
        let r = self.map.load(addr, width);
        self.obs.note(false, addr.get(), width, r.as_ref().map(|v| *v));
        if let Some(s) = self.obs.stack.as_mut().filter(|_| r.is_ok()) {
            s.access(false, addr.get(), width.bytes() as u8);
        }
        if let (Some(t), Ok(v)) = (self.obs.trust.as_mut(), r.as_ref()) {
            t.access.access(false, addr.get(), width.bytes() as u32, *v);
        }
        if let (Some(e), Ok(v)) = (self.obs.effects.as_mut(), r.as_ref()) {
            e.access(false, self.obs.pc, addr.get(), width.bytes() as u32, *v);
        }
        if let Some(d) = self.obs.dcache.as_mut().filter(|_| r.is_ok()) {
            d.access(false, addr.get(), width.bytes() as u32);
        }
        r
    }

    fn store(&mut self, addr: Addr, width: Width, value: u32) -> EmuResult<()> {
        self.obs.note(true, addr.get(), width, Ok(value & width.mask()));
        if let Some(hit) = self.obs.denied.take() {
            return Err(EmuError::InvalidArgument(format!(
                "store of {} bytes to {:#x} by the block at {:#x} denied by watch {}",
                hit.size, hit.addr, hit.pc, hit.id
            )));
        }
        let r = self.map.store(addr, width, value);
        if let Some(s) = self.obs.stack.as_mut().filter(|_| r.is_ok()) {
            s.access(true, addr.get(), width.bytes() as u8);
        }
        if let Some(t) = self.obs.trust.as_mut().filter(|_| r.is_ok()) {
            t.access.access(true, addr.get(), width.bytes() as u32, value);
        }
        if let Some(e) = self.obs.effects.as_mut().filter(|_| r.is_ok()) {
            e.access(true, self.obs.pc, addr.get(), width.bytes() as u32, value & width.mask());
        }
        if let Some(d) = self.obs.dcache.as_mut().filter(|_| r.is_ok()) {
            d.access(true, addr.get(), width.bytes() as u32);
        }
        r
    }

    fn fetch(&mut self, addr: Addr, out: &mut [u8]) -> EmuResult<()> {
        self.map.fetch(addr, out)
    }

    fn stop_after_insn(&self) -> bool {
        self.obs.exact && self.obs.stopped.is_some()
    }

    fn probes_insns(&self) -> bool {
        self.obs.stack.is_some() || self.obs.trust.is_some() || self.obs.dcache.is_some() || self.obs.effects.is_some()
    }

    fn insn_done(&mut self, insn: &Insn, pc: u32, r: &[u32; 32]) {
        if let Some(e) = self.obs.effects.as_mut() {
            e.insn(pc);
        }
        if let Some(s) = self.obs.stack.as_mut() {
            s.insn(insn, pc, r);
        }
        if let Some(t) = self.obs.trust.as_mut() {
            t.insn(insn, pc, r);
        }
        if let Some(d) = self.obs.dcache.as_mut() {
            d.insn(insn, pc, r);
        }
    }
}
