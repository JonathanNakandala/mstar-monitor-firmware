//! Access width and little-endian byte conversion.

/// Width of a memory or register access. The AEON core and the 8051 bridge only issue 1, 2 and 4 byte accesses.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Width {
    /// 1 byte.
    Byte,
    /// 2 bytes.
    Half,
    /// 4 bytes.
    Word,
}

impl Width {
    /// Size in bytes.
    #[must_use]
    pub const fn bytes(self) -> usize {
        match self {
            Self::Byte => 1,
            Self::Half => 2,
            Self::Word => 4,
        }
    }

    /// Mask of the value bits.
    #[must_use]
    pub const fn mask(self) -> u32 {
        match self {
            Self::Byte => 0xff,
            Self::Half => 0xffff,
            Self::Word => 0xffff_ffff,
        }
    }

    /// The width for a byte count, if it is 1, 2 or 4.
    #[must_use]
    pub const fn from_bytes(n: usize) -> Option<Self> {
        match n {
            1 => Some(Self::Byte),
            2 => Some(Self::Half),
            4 => Some(Self::Word),
            _ => None,
        }
    }

    /// Reads a little-endian value from the first `self.bytes()` bytes of `data`; `None` if it is shorter.
    #[must_use]
    pub fn read_le(self, data: &[u8]) -> Option<u32> {
        let src = data.get(..self.bytes())?;
        Some(src.iter().enumerate().fold(0u32, |acc, (i, b)| acc | u32::from(*b) << (8 * i)))
    }

    /// Writes `value` little-endian into the first `self.bytes()` bytes of `out`; false if `out` is shorter.
    pub fn write_le(self, value: u32, out: &mut [u8]) -> bool {
        let Some(dst) = out.get_mut(..self.bytes()) else { return false };
        for (i, b) in dst.iter_mut().enumerate() {
            *b = (value >> (8 * i)) as u8;
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    proptest! {
        #[test]
        fn le_round_trip(value: u32, w in prop_oneof![Just(Width::Byte), Just(Width::Half), Just(Width::Word)]) {
            let mut buf = [0u8; 4];
            prop_assert!(w.write_le(value, &mut buf));
            prop_assert_eq!(w.read_le(&buf), Some(value & w.mask()));
        }
    }

    #[test]
    fn short_buffers_are_refused() {
        assert_eq!(Width::Word.read_le(&[1, 2]), None);
        assert!(!Width::Half.write_le(1, &mut [0]));
    }

    #[test]
    fn from_bytes_rejects_odd_sizes() {
        assert_eq!(Width::from_bytes(3), None);
        assert_eq!(Width::from_bytes(4), Some(Width::Word));
    }
}
