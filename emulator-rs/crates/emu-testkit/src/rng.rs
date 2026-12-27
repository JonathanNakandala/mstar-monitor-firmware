//! A tiny seeded generator (xorshift64*), so random cases are reproducible without a dependency.

/// xorshift64* (Vigna): fast, full period over non-zero states, good enough for test inputs (not for statistics).
#[derive(Clone, Debug)]
pub struct XorShift64(u64);

impl XorShift64 {
    /// A generator for `seed`; 0 is mapped to a fixed non-zero state (xorshift cannot leave 0).
    #[must_use]
    pub fn new(seed: u64) -> Self {
        Self(if seed == 0 { 0x9E37_79B9_7F4A_7C15 } else { seed })
    }

    /// The next 64 bits.
    pub fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.0 = x;
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    /// The next 32 bits (the high half, which is the better one).
    pub fn next_u32(&mut self) -> u32 {
        (self.next_u64() >> 32) as u32
    }

    /// A value in `0..bound` (`bound` 0 gives 0). Slightly biased for huge bounds, irrelevant for tests.
    pub fn below(&mut self, bound: u32) -> u32 {
        if bound == 0 { 0 } else { ((u64::from(self.next_u32()) * u64::from(bound)) >> 32) as u32 }
    }

    /// A 32-bit value biased to the edges that expose carry, overflow and sign bugs (30% of draws).
    pub fn edge_u32(&mut self) -> u32 {
        const EDGE: [u32; 10] = [0, 1, 2, 0x7F, 0x80, 0xFFFF, 0x7FFF_FFFF, 0x8000_0000, 0xFFFF_FFFE, 0xFFFF_FFFF];
        if self.below(10) < 3 {
            let pick = self.below(EDGE.len() as u32) as usize;
            EDGE.get(pick).copied().unwrap_or(0)
        } else {
            self.next_u32()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn same_seed_same_stream_and_zero_seed_works() {
        let (mut a, mut b) = (XorShift64::new(42), XorShift64::new(42));
        assert!((0..100).all(|_| a.next_u64() == b.next_u64()));
        let mut z = XorShift64::new(0);
        assert_ne!(z.next_u64(), 0);
        assert_ne!(XorShift64::new(1).next_u64(), XorShift64::new(2).next_u64());
    }

    #[test]
    fn known_first_value_is_stable() {
        // xorshift64* from state 1: x ^= x>>12 (1), x ^= x<<25 (0x2000001), x ^= x>>27 (0x2000001), * M.
        assert_eq!(XorShift64::new(1).next_u64(), 0x0200_0001_u64.wrapping_mul(0x2545_F491_4F6C_DD1D));
    }

    #[test]
    fn below_stays_in_range_and_edges_appear() {
        let mut r = XorShift64::new(7);
        assert!((0..1000).all(|_| r.below(13) < 13));
        assert_eq!(r.below(0), 0);
        assert!((0..2000).any(|_| r.edge_u32() == 0xFFFF_FFFF));
    }
}
