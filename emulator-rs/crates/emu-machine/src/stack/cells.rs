//! Per-byte facts about stack memory: fresh frame bytes nobody has written yet, and slots holding saved registers.

use std::collections::{BTreeMap, HashMap};

/// Bytes per bitmap page.
const PAGE: u32 = 4096;
const WORDS: usize = (PAGE / 64) as usize;

/// Longest frame marked as fresh in one step (a larger jump of r1 is a stack switch, not a frame).
const MAX_FRESH: u32 = 0x2_0000;

#[derive(Default)]
pub(crate) struct Cells {
    /// Bytes of an allocated frame that have not been stored to.
    fresh: HashMap<u32, Box<[u64; WORDS]>>,
    /// Slot address of a saved register to the pc of the store that saved it.
    saved: BTreeMap<u32, u32>,
}

impl Cells {
    /// r1 fell from `old` to `new`: the bytes between are fresh.
    pub(crate) fn allocate(&mut self, new: u32, old: u32) {
        if old.wrapping_sub(new) <= MAX_FRESH {
            self.mark(new, old, true);
        }
    }

    /// Everything below `sp` in the stack that starts at `low` is dead: its saved slots are free again.
    pub(crate) fn release(&mut self, low: u32, sp: u32) {
        if low < sp {
            let dead: Vec<u32> = self.saved.range(low..sp).map(|(a, _)| *a).collect();
            for a in dead {
                self.saved.remove(&a);
            }
        }
    }

    pub(crate) fn clear(&mut self) {
        self.fresh.clear();
        self.saved.clear();
    }

    /// Sets or clears the bits of `[from, to)`, a 64-bit word at a time.
    fn mark(&mut self, from: u32, to: u32, on: bool) {
        let mut at = from;
        while at < to {
            let bit = at % 64;
            let count = (64 - bit).min(to - at);
            let mask = (u64::MAX >> (64 - count)) << bit;
            let (page, word) = (at / PAGE, (at % PAGE / 64) as usize);
            let found = if on {
                Some(self.fresh.entry(page).or_insert_with(|| Box::new([0; WORDS])))
            } else {
                self.fresh.get_mut(&page)
            };
            if let Some(w) = found.and_then(|p| p.get_mut(word)) {
                *w = if on { *w | mask } else { *w & !mask };
            }
            at = at.saturating_add(count);
        }
    }

    pub(crate) fn write(&mut self, addr: u32, size: u8) {
        self.mark(addr, addr.saturating_add(u32::from(size)), false);
    }

    /// True if any byte of the access was never written since its frame was made.
    pub(crate) fn reads_fresh(&self, addr: u32, size: u8) -> bool {
        (addr..addr.saturating_add(u32::from(size))).any(|a| {
            let word = self.fresh.get(&(a / PAGE)).and_then(|p| p.get((a % PAGE / 64) as usize));
            word.is_some_and(|w| w & 1 << (a % 64) != 0)
        })
    }

    /// A saved word slot the access overlaps: `(slot, pc of the save)`.
    pub(crate) fn saved_under(&self, addr: u32, size: u8) -> Option<(u32, u32)> {
        let end = addr.saturating_add(u32::from(size));
        self.saved.range(addr.saturating_sub(3)..end).next().map(|(a, pc)| (*a, *pc))
    }

    pub(crate) fn save(&mut self, slot: u32, pc: u32) {
        self.saved.insert(slot, pc);
    }
}
