//! The flight recorder's ring: the start of every block the run loop executes, newest last. Off by default; when on, a
//! pass of the run loop costs one store of 12 bytes into a preallocated ring (a block is up to 64 instructions), so the
//! fast path does not change. What is kept is the block start (`pc`) and `icount` there: the instructions of a block follow
//! each other from its `pc` (a jump ends it), so a viewer decodes them from memory. The tick handler's nested blocks and a
//! single [`Machine::step_insn`] are not recorded.

use crate::machine::Machine;

/// The ring: `(pc, icount)` per block.
#[derive(Clone, Debug)]
pub(crate) struct BlockRing {
    buf: Vec<(u32, u64)>,
    next: usize,
    full: bool,
}

impl BlockRing {
    pub(crate) fn new(cap: usize) -> Self {
        Self { buf: vec![(0, 0); cap.max(1)], next: 0, full: false }
    }

    /// Notes a block start (the hot path: one store and a wrap test).
    #[inline]
    pub(crate) fn push(&mut self, pc: u32, icount: u64) {
        if let Some(slot) = self.buf.get_mut(self.next) {
            *slot = (pc, icount);
        }
        self.next += 1;
        if self.next == self.buf.len() {
            self.next = 0;
            self.full = true;
        }
    }

    fn blocks(&self) -> Vec<(u32, u64)> {
        let (old, new) = self.buf.split_at(self.next);
        if self.full { new.iter().chain(old).copied().collect() } else { old.to_vec() }
    }
}

impl Machine {
    /// Starts recording the last `capacity` blocks (0 stops and forgets them).
    pub fn record_blocks(&mut self, capacity: usize) {
        self.obs.ring = (capacity > 0).then(|| BlockRing::new(capacity));
    }

    /// The recorded blocks as `(pc, icount at the start)`, oldest first; empty when not recording.
    #[must_use]
    pub fn recorded_blocks(&self) -> Vec<(u32, u64)> {
        self.obs.ring.as_ref().map(BlockRing::blocks).unwrap_or_default()
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used)]
    use super::BlockRing;

    #[test]
    fn the_ring_keeps_the_newest_in_order() {
        let mut r = BlockRing::new(3);
        assert!(r.blocks().is_empty());
        (1..=2).for_each(|i| r.push(i, u64::from(i) * 10));
        assert_eq!(r.blocks(), [(1, 10), (2, 20)]);
        (3..=5).for_each(|i| r.push(i, u64::from(i) * 10));
        assert_eq!(r.blocks(), [(3, 30), (4, 40), (5, 50)]);
    }

    #[test]
    fn a_machine_records_block_starts_only_when_asked() {
        let mut m = crate::Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap();
        let _ = m.step(10);
        assert!(m.recorded_blocks().is_empty());
        let start = m.cpu.pc;
        m.record_blocks(4);
        let _ = m.step(10);
        assert_eq!(m.recorded_blocks().first().map(|b| b.0), Some(start));
        m.record_blocks(0);
        assert!(m.recorded_blocks().is_empty());
    }
}
