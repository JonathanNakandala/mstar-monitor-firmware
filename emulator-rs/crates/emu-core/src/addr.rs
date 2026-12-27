//! A 32-bit AEON address.

use crate::Width;
use std::fmt;

/// A byte address in the AEON 32-bit address space. A newtype so an address cannot be mixed up with a value.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Addr(u32);

impl Addr {
    /// Wraps a raw address.
    #[must_use]
    pub const fn new(raw: u32) -> Self {
        Self(raw)
    }

    /// The raw address.
    #[must_use]
    pub const fn get(self) -> u32 {
        self.0
    }

    /// The address `delta` bytes on, wrapping at 2^32 as the hardware does.
    #[must_use]
    pub const fn wrapping_add(self, delta: u32) -> Self {
        Self(self.0.wrapping_add(delta))
    }

    /// True if the address is a multiple of the access size.
    #[must_use]
    pub const fn is_aligned(self, width: Width) -> bool {
        self.0 & (width.bytes() as u32 - 1) == 0
    }

    /// Offset of `self` from `base` if it lies in `base..base + size`.
    #[must_use]
    pub const fn offset_in(self, base: Addr, size: u32) -> Option<u32> {
        let off = self.0.wrapping_sub(base.0);
        if self.0 >= base.0 && off < size { Some(off) } else { None }
    }
}

impl From<u32> for Addr {
    fn from(raw: u32) -> Self {
        Self(raw)
    }
}

impl fmt::Display for Addr {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:#010x}", self.0)
    }
}

impl fmt::LowerHex for Addr {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        fmt::LowerHex::fmt(&self.0, f)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn display_is_eight_hex_digits() {
        assert_eq!(Addr::new(0x100).to_string(), "0x00000100");
    }

    #[test]
    fn alignment() {
        assert!(Addr::new(0x102).is_aligned(Width::Half));
        assert!(!Addr::new(0x102).is_aligned(Width::Word));
        assert!(Addr::new(0x103).is_aligned(Width::Byte));
    }

    #[test]
    fn offset_in_bounds() {
        let base = Addr::new(0xb000_0000);
        assert_eq!(Addr::new(0xb000_0010).offset_in(base, 0x10000), Some(0x10));
        assert_eq!(Addr::new(0xb001_0000).offset_in(base, 0x10000), None);
        assert_eq!(Addr::new(0xafff_ffff).offset_in(base, 0x10000), None);
    }

    #[test]
    fn add_wraps() {
        assert_eq!(Addr::new(0xffff_fffe).wrapping_add(4).get(), 2);
    }
}
