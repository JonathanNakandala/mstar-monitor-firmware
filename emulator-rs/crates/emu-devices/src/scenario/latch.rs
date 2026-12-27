//! Flag and event latches: bits armed by the scenario, cleared by the firmware's acknowledge (write-1-to-clear and
//! one-shot events).

use super::plan::{Ack, LatchDef};

/// A latch at run time.
#[derive(Clone, Debug)]
pub(super) struct Latch {
    pub(super) def: LatchDef,
    pending: u32,
}

impl Latch {
    /// A latch with nothing pending.
    #[must_use]
    pub(super) fn new(def: LatchDef) -> Self {
        Self { def, pending: 0 }
    }

    /// Bits pending now.
    #[must_use]
    pub(super) fn pending(&self) -> u32 {
        self.pending
    }

    /// Sets bits (a packet arrived, an event happened).
    pub(super) fn arm(&mut self, bits: u32) {
        self.pending |= bits;
    }

    /// Drops every pending bit.
    pub(super) fn clear(&mut self) {
        self.pending = 0;
    }

    /// True if byte `addr` is one of the latch bytes (not the acknowledge byte).
    #[must_use]
    pub(super) fn covers(&self, addr: u32) -> bool {
        addr >= self.def.addr && addr < self.def.addr + u32::from(self.def.size)
    }

    /// True if the firmware acknowledges through `addr` only.
    #[must_use]
    pub(super) fn acks_at(&self, addr: u32) -> bool {
        self.def.ack_addr == Some(addr)
    }

    /// The byte of the pending word at `addr`.
    #[must_use]
    pub(super) fn byte(&self, addr: u32) -> u8 {
        (self.pending >> (8 * (addr - self.def.addr))) as u8
    }

    /// A store of byte `value` at `addr`; returns true if the latch took part. A latch with its own acknowledge byte
    /// ignores stores to its data bytes.
    pub(super) fn store(&mut self, addr: u32, value: u8) -> bool {
        if self.acks_at(addr) {
            self.pending &= !u32::from(value);
            return true;
        }
        if !self.covers(addr) || self.def.ack_addr.is_some() {
            return false;
        }
        let bits = u32::from(value) << (8 * (addr - self.def.addr));
        match self.def.ack {
            Ack::ClearOnes => self.pending &= !bits,
            Ack::Level => {}
            Ack::Masked(mask) => {
                if bits & mask != 0 {
                    self.pending = 0;
                }
            }
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn latch(size: u8, ack: Ack, ack_addr: Option<u32>) -> Latch {
        Latch::new(LatchDef { addr: 0x100, size, ack, ack_addr, origin: 0 })
    }

    #[test]
    fn write_one_to_clear_clears_only_the_ones() {
        let mut l = latch(2, Ack::ClearOnes, None);
        l.arm(0x0018);
        l.store(0x100, 0x08);
        assert_eq!(l.pending(), 0x10);
        l.store(0x100, 0xFF);
        assert_eq!(l.pending(), 0);
        l.arm(0x4000);
        assert_eq!(l.byte(0x101), 0x40);
        l.store(0x101, 0xC0);
        assert_eq!(l.pending(), 0);
    }

    #[test]
    fn masked_event_clears_on_the_acknowledge_nibble_only() {
        let mut l = latch(2, Ack::Masked(0x4444), None);
        l.arm(0x8888);
        l.store(0x100, 0x88);
        assert_eq!(l.pending(), 0x8888, "writing the event bits themselves does not acknowledge");
        l.store(0x100, 0x44);
        assert_eq!(l.pending(), 0);
    }

    #[test]
    fn a_separate_acknowledge_byte_is_the_only_way_to_clear() {
        let mut l = latch(1, Ack::ClearOnes, Some(0x105));
        l.arm(0x0A);
        assert!(!l.store(0x100, 0xFF));
        assert_eq!(l.pending(), 0x0A);
        assert!(l.store(0x105, 0x02));
        assert_eq!(l.pending(), 0x08);
    }
}
