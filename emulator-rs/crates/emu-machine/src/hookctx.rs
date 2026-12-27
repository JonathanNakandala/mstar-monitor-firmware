//! Hook-scoped access: what a caller hook may do with the machine while it runs.
//!
//! A caller hook runs inside the CPU loop, so it cannot call the library (the handle is busy). [`HookCtx`] is the part of
//! the machine the loop lends it for the duration of the call: loads and stores through the bus (Python `memory.r1/w1`
//! and friends, register side effects included), a side-effect-free block read (`memory.read`), and the strict register
//! table's add-if-absent and remove (the DDC host's use of `bus.table`). It cannot add or remove hooks, run, or touch
//! the snapshot; the borrow ends when the hook returns.

use crate::machine::Machine;
use emu_aeon_exec::{CpuMemory, HookAction};
use emu_bus::{Access, RegisterFile};
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::cell::{Cell, RefCell};
use std::rc::Rc;

const HOOK_RUN: u32 = 0;
const HOOK_REDIRECT: u32 = 1;
const HOOK_STOP: u32 = 2;

/// The machine as a hook sees it.
pub struct HookCtx<'a> {
    mem: &'a mut dyn CpuMemory,
    regs: &'a Rc<RefCell<RegisterFile>>,
    seq: &'a Rc<Cell<u64>>,
    /// The board's tick counter word (`interrupt.tick_word`), if it has one.
    tick_word: Option<u32>,
}

impl HookCtx<'_> {
    /// Side-effect-free read of `len` bytes (register space is refused).
    ///
    /// # Errors
    /// `BadAccess` if the range is not memory.
    pub fn read(&mut self, addr: u32, len: usize) -> EmuResult<Vec<u8>> {
        let mut out = vec![0u8; len];
        self.mem.fetch(Addr::new(addr), &mut out)?;
        Ok(out)
    }

    /// A load of 1, 2 or 4 bytes as the firmware would issue it (register reads have side effects).
    ///
    /// # Errors
    /// `BadAccess` outside every region, or what a register refuses.
    pub fn load(&mut self, addr: u32, width: Width) -> EmuResult<u32> {
        self.mem.load(Addr::new(addr), width)
    }

    /// A store of 1, 2 or 4 bytes as the firmware would issue it.
    ///
    /// # Errors
    /// `BadAccess`, `ReadOnlyStore` to flash, or what a register refuses.
    pub fn store(&mut self, addr: u32, width: Width, value: u32) -> EmuResult<()> {
        self.mem.store(Addr::new(addr), width, value)
    }

    /// Writes `data` byte by byte (as [`Machine::write_memory`]); the bytes before a failing one stay written.
    ///
    /// # Errors
    /// `InvalidArgument` if the range wraps past 4 GiB; else as [`HookCtx::store`].
    pub fn write(&mut self, addr: u32, data: &[u8]) -> EmuResult<()> {
        if u64::from(addr) + data.len() as u64 > 1 << 32 {
            return Err(EmuError::InvalidArgument(format!("{} bytes at {addr:#x} wrap past 4 GiB", data.len())));
        }
        for (offset, byte) in (0u32..).zip(data) {
            self.mem.store(Addr::new(addr + offset), Width::Byte, u32::from(*byte))?;
        }
        Ok(())
    }

    /// Virtual time: the tick counter word (as [`Machine::now`]).
    ///
    /// # Errors
    /// A failed load (the word is outside memory).
    pub fn now(&mut self) -> EmuResult<u32> {
        let word = self
            .tick_word
            .ok_or_else(|| EmuError::InvalidArgument("board has no $.interrupt.tick_word (no virtual time)".into()))?;
        self.load(word, Width::Word)
    }

    /// How many watch hits have happened so far (the `seq` of the last one): a mark of where in the hit order this hook
    /// ran, so the caller can tell the hits before it from the hits after it.
    #[must_use]
    pub fn watch_seq(&self) -> u64 {
        self.seq.get()
    }

    /// True if the strict register table has an entry at `addr`.
    #[must_use]
    pub fn table_has(&self, addr: u32) -> bool {
        self.regs.borrow().strict().table().get(addr).is_some()
    }

    /// Adds `addr` with `access` ("r", "w", "rw") and `phase` if the table has no entry there; true if added.
    ///
    /// # Errors
    /// `InvalidArgument` for an access text that is not r, w or rw.
    pub fn table_add_if_absent(&mut self, addr: u32, access: &str, phase: &str) -> EmuResult<bool> {
        let access =
            Access::parse(access).ok_or_else(|| EmuError::InvalidArgument(format!("bad access text {access:?}")))?;
        Ok(self.regs.borrow_mut().strict_mut().table_mut().add_if_absent(addr, access, phase))
    }

    /// Removes the entry at `addr` (none is not an error).
    pub fn table_remove(&mut self, addr: u32) {
        self.regs.borrow_mut().strict_mut().table_mut().remove(addr);
    }
}

impl Machine {
    /// As [`Machine::add_call_hook`], and the hook also gets a [`HookCtx`] for memory and the register table. The
    /// hook must not add or remove other hooks.
    pub fn add_call_hook_ctx(
        &mut self,
        address: u32,
        mut hook: impl FnMut(&mut [u32; 32], &mut u32, &mut HookCtx<'_>) -> EmuResult<u32> + 'static,
    ) {
        let regs_file = Rc::clone(&self.regs);
        let seq = self.obs.seq_cell();
        let tick_word = self.board.interrupt.tick_word;
        self.cpu.add_hook(
            address,
            Box::new(move |c, mem| {
                let mut regs = c.r;
                let mut pc = c.pc;
                let code = hook(&mut regs, &mut pc, &mut HookCtx { mem, regs: &regs_file, seq: &seq, tick_word })?;
                c.r = regs;
                match code {
                    HOOK_RUN => Ok(HookAction::Run),
                    HOOK_REDIRECT => Ok(HookAction::Goto(pc)),
                    HOOK_STOP => Ok(HookAction::Stop),
                    other => Err(EmuError::InvalidArgument(format!("hook at {address:#x} returned action {other}"))),
                }
            }),
        );
    }

    /// Installs a caller hook at `address`, replacing any hook there (machine hooks included: see
    /// [`Machine::has_hook`]). The hook sees r0..r31 and the pc (the hooked address) and may change both; it returns
    /// 0 (run on), 1 (continue at the pc it wrote) or 2 (stop); any other code is an `InvalidArgument` error that
    /// ends the run. Like every hook it must not add or remove other hooks.
    pub fn add_call_hook(
        &mut self,
        address: u32,
        mut hook: impl FnMut(&mut [u32; 32], &mut u32) -> EmuResult<u32> + 'static,
    ) {
        self.add_call_hook_ctx(address, move |regs, pc, _| hook(regs, pc));
    }
}
