//! Hooks: code that runs when execution reaches an address, standing in for a routine or observing it.
//!
//! The Python `Cpu.hooks` maps an address to `hook(cpu) -> next pc | None`, called at the top of the run loop before
//! the instruction at that address (blocks are split before hooked addresses). Here the return value is a
//! [`HookAction`].

use crate::Cpu;
use crate::memory::CpuMemory;
use emu_core::EmuResult;

/// What a hook decided.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum HookAction {
    /// Execute the instruction at this address as usual (Python: the hook returned `cpu.pc`).
    Run,
    /// Continue at this address instead; the instruction is not executed and `icount` does not change.
    Goto(u32),
    /// Stop the run here (Python: the hook returned `None`); [`Cpu::run_until`] returns this pc.
    Stop,
}

/// A hook. It may change the CPU and memory; it must not add or remove hooks other than itself.
pub type Hook = Box<dyn FnMut(&mut Cpu, &mut dyn CpuMemory) -> EmuResult<HookAction>>;

/// The tick or other event callback, called between blocks once `icount >= next_event`.
pub type EventFn = Box<dyn FnMut(&mut Cpu, &mut dyn CpuMemory) -> EmuResult<()>>;

/// A 64 Ki-bit filter of the addresses that ever had a hook: a miss proves there is none, so the per-block and per-
/// instruction "is there a hook here" test skips the map walk. Bits are never cleared (a removed hook leaves a false
/// positive that costs one map lookup, as before).
#[derive(Clone)]
pub(crate) struct HookFilter(Box<[u64; 1024]>);

impl HookFilter {
    pub(crate) fn new() -> Self {
        Self(Box::new([0; 1024]))
    }

    fn slot(address: u32) -> (usize, u64) {
        let bit = (address >> 1) as usize & 0xFFFF;
        (bit >> 6, 1 << (bit & 63))
    }

    pub(crate) fn add(&mut self, address: u32) {
        let (word, mask) = Self::slot(address);
        if let Some(w) = self.0.get_mut(word) {
            *w |= mask;
        }
    }

    #[inline]
    pub(crate) fn maybe(&self, address: u32) -> bool {
        let (word, mask) = Self::slot(address);
        self.0.get(word).is_none_or(|w| w & mask != 0)
    }
}
