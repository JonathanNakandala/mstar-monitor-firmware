//! A flat bit set over the 16 MiB register space: the front filter of the register read and write path.

use crate::map::{MMIO, MMIO_SIZE};

/// One bit per byte address of the register space (0xa0000000 to 0xa0ffffff), 2 MiB of zeroed memory the operating
/// system hands out lazily. It answers "was this address seen" in a load and a mask, where the ordered maps behind it
/// (which stay the record) take a tree walk. Addresses outside the space have no bit: [`RegBits::index`] is `None`.
#[derive(Clone)]
pub struct RegBits {
    words: Vec<u64>,
}

impl Default for RegBits {
    fn default() -> Self {
        Self { words: vec![0; MMIO_SIZE as usize / 64] }
    }
}

impl std::fmt::Debug for RegBits {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "RegBits({} set)", self.words.iter().map(|w| w.count_ones()).sum::<u32>())
    }
}

impl RegBits {
    /// The bit index of `addr`, `None` outside the register space.
    #[inline]
    #[must_use]
    pub fn index(addr: u32) -> Option<usize> {
        let off = addr.wrapping_sub(MMIO.get());
        (off < MMIO_SIZE).then_some(off as usize)
    }

    /// True if the bit at `index` is set.
    #[inline]
    #[must_use]
    pub fn get(&self, index: usize) -> bool {
        self.words.get(index >> 6).is_some_and(|w| w >> (index & 63) & 1 != 0)
    }

    /// Sets the bit at `index`.
    #[inline]
    pub fn set(&mut self, index: usize) {
        if let Some(w) = self.words.get_mut(index >> 6) {
            *w |= 1 << (index & 63);
        }
    }

    /// Clears the bit at `index`.
    #[inline]
    pub fn clear(&mut self, index: usize) {
        if let Some(w) = self.words.get_mut(index >> 6) {
            *w &= !(1 << (index & 63));
        }
    }

    /// Clears every bit.
    pub fn reset(&mut self) {
        self.words.fill(0);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn set_get_clear_and_range() {
        let mut b = RegBits::default();
        let i = RegBits::index(0xa020_5e01).unwrap();
        assert!(!b.get(i));
        b.set(i);
        assert!(b.get(i) && !b.get(i + 1));
        b.clear(i);
        assert!(!b.get(i));
        assert!(RegBits::index(0x9fff_ffff).is_none() && RegBits::index(0xa100_0000).is_none());
        assert_eq!(RegBits::index(0xa0ff_ffff), Some(0xff_ffff));
    }
}
