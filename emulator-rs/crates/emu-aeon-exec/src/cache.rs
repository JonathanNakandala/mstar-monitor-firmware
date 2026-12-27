//! The block cache: decoded blocks keyed by start address, validated by their bytes.
//!
//! Python keeps a translated block per start address and re-translates when the code bytes under it changed (the loader
//! stub rewrites code, stage 2 replaces low memory) or when the XIP switch or the bus-error switch changed; adding or
//! removing a hook clears the whole cache. This cache does the same with a direct-mapped table: a collision only
//! evicts, and a re-translation of identical bytes inserts the same `executed` keys, so nothing observable changes.

use crate::block::BLOCK_LIMIT;
use crate::memory::CpuMemory;
use crate::step::Decoded;
use emu_core::Addr;

/// Number of slots (a power of two).
const SLOTS: usize = 1 << 14;

/// A translated block with the bytes it was translated from.
pub(crate) struct CachedBlock {
    pub(crate) start: u32,
    pub(crate) end: u32,
    pub(crate) generation: u32,
    pub(crate) shape: u8,
    code: Vec<u8>,
    pub(crate) insns: Vec<Decoded>,
    /// How many of `insns`, from the first, the coverage sink has been given.
    pub(crate) noted: usize,
}

impl CachedBlock {
    /// Records a block; `None` (not cached) if its bytes cannot be read back.
    pub(crate) fn new(
        start: u32,
        generation: u32,
        shape: u8,
        insns: Vec<Decoded>,
        mem: &mut dyn CpuMemory,
    ) -> Option<Self> {
        let end = insns.last().map_or(start, |d| d.pc.wrapping_add(d.len));
        let len = end.wrapping_sub(start) as usize;
        if len == 0 || len > BLOCK_LIMIT * 4 {
            return None;
        }
        let mut code = vec![0u8; len];
        mem.fetch(Addr::new(start), &mut code).ok()?;
        Some(Self { start, end, generation, shape, code, insns, noted: 0 })
    }

    /// Whether the memory under the block still holds the bytes it was translated from.
    pub(crate) fn matches(&self, mem: &mut dyn CpuMemory, buf: &mut [u8; BLOCK_LIMIT * 4]) -> bool {
        let Some(window) = buf.get_mut(..self.code.len()) else { return false };
        mem.fetch(Addr::new(self.start), window).is_ok() && *window == *self.code
    }
}

/// The table and its invalidation counter.
pub(crate) struct BlockCache {
    pub(crate) entries: Vec<Option<CachedBlock>>,
    /// Bumped by anything that changes block shapes (hooks added or removed).
    pub(crate) generation: u32,
}

impl BlockCache {
    pub(crate) fn new() -> Self {
        // The table is allocated by `ensure` on the first `step_block`: a core that only single-steps (the rungs and
        // the bare runner make one core per vector) never pays for its ~1 MiB.
        Self { entries: Vec::new(), generation: 0 }
    }

    /// Allocates the table (once).
    pub(crate) fn ensure(&mut self) {
        if self.entries.is_empty() {
            self.entries = (0..SLOTS).map(|_| None).collect();
        }
    }

    /// The slot for a start address.
    pub(crate) fn slot(start: u32) -> usize {
        ((start >> 1) as usize ^ (start >> 15) as usize) & (SLOTS - 1)
    }

    /// Forgets every block.
    pub(crate) fn clear(&mut self) {
        self.generation = self.generation.wrapping_add(1);
    }
}
