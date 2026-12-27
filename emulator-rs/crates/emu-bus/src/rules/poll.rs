//! The poll guard: a register read again and again without any write in between stops the run.

use crate::RegBits;
use crate::map::MMIO_SIZE;
use emu_core::{Addr, EmuError, EmuResult};
use std::collections::{HashMap, HashSet};
use std::hash::{BuildHasherDefault, Hasher};

/// Reads of one address, with no write anywhere in between, before the run stops as `Stuck`.
pub const POLL_LIMIT: u32 = 100_000;

/// Capture engine status bytes (word +0x20 of banks 0x1304, 0x130a, 0x130c) which the firmware polls in a counted loop
/// (`port_wait_status_bits`, UP2718Q 0x23ecf5: it gives up after 65534 polls) and whose callers chain several such
/// waits with no write in between. With no frame coming in, the chain passes [`POLL_LIMIT`] and still ends.
const BOUNDED_WAITS: [u32; 3] = [0xA026_0840, 0xA026_1440, 0xA026_1840];

/// The limit of a [`BOUNDED_WAITS`] byte: fifteen full waits; an uncounted loop on one still stops.
const BOUNDED_WAIT_LIMIT: u32 = 1_000_000;

/// A multiplicative hasher for the 32-bit addresses (the default `SipHash` costs more than the rest of a register read).
#[derive(Default)]
pub struct AddrHasher(u64);

impl Hasher for AddrHasher {
    fn finish(&self) -> u64 {
        self.0
    }

    fn write(&mut self, bytes: &[u8]) {
        for b in bytes {
            self.0 = (self.0.rotate_left(5) ^ u64::from(*b)).wrapping_mul(0x517c_c1b7_2722_0a95);
        }
    }

    fn write_u32(&mut self, n: u32) {
        self.0 = (self.0.rotate_left(5) ^ u64::from(n)).wrapping_mul(0x517c_c1b7_2722_0a95);
    }
}

const PAGE: usize = 1024;

/// Counts consecutive reads per address; any write forgets all counts. Counts of register-space
/// addresses live in lazily allocated pages with a list of the non-zero ones, so a read is an index and a write
/// clears only what was counted; addresses outside the register space use a map.
#[derive(Debug, Clone, Default)]
pub struct PollGuard {
    pages: Vec<Option<Box<[u32; PAGE]>>>,
    touched: Vec<usize>,
    other: HashMap<u32, u32, BuildHasherDefault<AddrHasher>>,
    /// Inside a tick handler, and the addresses it has read so far.
    in_tick: bool,
    tick_seen: HashSet<u32, BuildHasherDefault<AddrHasher>>,
}

impl PollGuard {
    /// Marks the start (`true`) or end of a tick handler run. The handler's first read of each address is not counted:
    /// a handler that reads a status byte once per tick is no poll, and a long wait that writes no register would
    /// otherwise add one such read per tick until the limit. A handler that polls still counts from its second read.
    pub fn set_in_tick(&mut self, in_tick: bool) {
        self.in_tick = in_tick;
        self.tick_seen.clear();
    }

    /// Counts one read of `addr` and returns the new count (0 for a read that is not counted).
    #[inline]
    pub fn hit(&mut self, addr: u32) -> u32 {
        if self.in_tick && self.tick_seen.insert(addr) {
            return 0;
        }
        let Some(i) = RegBits::index(addr) else {
            let c = self.other.entry(addr).or_insert(0);
            *c += 1;
            return *c;
        };
        if self.pages.is_empty() {
            self.pages.resize_with(MMIO_SIZE as usize / PAGE, || None);
        }
        let Some(slot) = self.pages.get_mut(i / PAGE) else { return 0 };
        let Some(c) = slot.get_or_insert_with(|| Box::new([0; PAGE])).get_mut(i % PAGE) else { return 0 };
        *c += 1;
        if *c == 1 {
            self.touched.push(i);
        }
        *c
    }

    /// Forgets every count (a write happened).
    #[inline]
    pub fn reset(&mut self) {
        for i in self.touched.drain(..) {
            if let Some(c) = self.pages.get_mut(i / PAGE).and_then(|p| p.as_mut()).and_then(|p| p.get_mut(i % PAGE)) {
                *c = 0;
            }
        }
        if !self.other.is_empty() {
            self.other.clear();
        }
    }

    /// Fails when `count` is past the limit.
    ///
    /// # Errors
    /// [`EmuError::Stuck`] naming the register.
    pub fn check(addr: u32, count: u32) -> EmuResult<()> {
        // The address list is looked at only past the usual limit, so an ordinary read pays one comparison.
        if count > POLL_LIMIT && (count > BOUNDED_WAIT_LIMIT || !BOUNDED_WAITS.contains(&addr)) {
            return Err(EmuError::Stuck(format!("register {} read {count} times without a write", Addr::new(addr))));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn limit_is_exclusive_and_a_write_resets() {
        let mut g = PollGuard::default();
        for _ in 0..POLL_LIMIT {
            let c = g.hit(7);
            assert!(PollGuard::check(7, c).is_ok());
        }
        assert!(PollGuard::check(7, g.hit(7)).is_err());
        g.reset();
        assert_eq!(g.hit(7), 1);
    }

    #[test]
    fn a_tick_handlers_first_read_of_an_address_is_not_counted() {
        let mut g = PollGuard::default();
        for _ in 0..3 {
            assert_eq!(g.hit(7), g.hit(8), "outside the handler every read counts");
        }
        for _ in 0..POLL_LIMIT {
            g.set_in_tick(true);
            assert_eq!(g.hit(7), 0);
            g.set_in_tick(false);
        }
        assert_eq!(g.hit(7), 4, "the handler's reads left the count alone");
        g.set_in_tick(true);
        assert_eq!((g.hit(7), g.hit(7), g.hit(7)), (0, 5, 6), "a poll inside the handler counts");
    }

    #[test]
    fn a_counted_hardware_wait_has_the_higher_limit() {
        for a in BOUNDED_WAITS {
            // Four waits of 65534 polls, as the capture rectangle read makes.
            assert!(PollGuard::check(a, 4 * 65_534).is_ok());
            assert!(PollGuard::check(a, BOUNDED_WAIT_LIMIT).is_ok());
            assert!(PollGuard::check(a, BOUNDED_WAIT_LIMIT + 1).is_err());
            assert!(PollGuard::check(a + 1, POLL_LIMIT + 1).is_err());
        }
    }
}
