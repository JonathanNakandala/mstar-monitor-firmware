//! The plain-latch register file: reads back what was written, byte by byte.

use crate::Region;
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::collections::BTreeMap;

/// Mirrors the Python `Bus.latch` (`devices.py`): a map from byte address to byte. A register that is in
/// `registers.json` or `documented.py` and has no special behaviour is a plain latch; a byte never written reads 0
/// [C]. Ordered (a `BTreeMap`) so the state hash can list it sorted without a copy and a sort.
///
/// This is the fast path the research recommends serving natively (6 to 8x over Python callbacks [I]).
/// Registers with behaviour (ports, BDMA/CRC, I2C, the XC sub-bank window) are wrapped around it by `emu-devices`.
#[derive(Debug, Clone, Default)]
pub struct LatchRegion {
    size: u32,
    bytes: BTreeMap<u32, u8>,
}

impl LatchRegion {
    /// A register file of `size` bytes, all reading 0.
    #[must_use]
    pub fn new(size: u32) -> Self {
        Self { size, bytes: BTreeMap::new() }
    }

    /// Written bytes in address order: `(offset, value)`.
    pub fn iter(&self) -> impl Iterator<Item = (u32, u8)> + '_ {
        self.bytes.iter().map(|(a, b)| (*a, *b))
    }

    /// Drops every latched byte (snapshot restore starts from this).
    pub fn clear(&mut self) {
        self.bytes.clear();
    }

    fn check(&self, offset: u32, width: Width) -> EmuResult<()> {
        if u64::from(offset) + width.bytes() as u64 <= u64::from(self.size) {
            Ok(())
        } else {
            Err(EmuError::BadAccess { addr: Addr::new(offset), width })
        }
    }
}

impl Region for LatchRegion {
    fn size(&self) -> u32 {
        self.size
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        self.check(offset, width)?;
        let get = |i: u32| u32::from(self.bytes.get(&(offset + i)).copied().unwrap_or(0));
        Ok((0..width.bytes() as u32).fold(0, |v, i| v | get(i) << (8 * i)))
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        self.check(offset, width)?;
        for i in 0..width.bytes() as u32 {
            self.bytes.insert(offset + i, (value >> (8 * i)) as u8);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_zero_before_a_write_and_back_after() {
        let mut l = LatchRegion::new(0x100);
        assert_eq!(l.read(0x10, Width::Word), Ok(0));
        l.write(0x10, Width::Half, 0xbeef).unwrap();
        assert_eq!(l.read(0x10, Width::Half), Ok(0xbeef));
        assert_eq!(l.read(0x11, Width::Byte), Ok(0xbe));
        assert_eq!(l.read(0x10, Width::Word), Ok(0xbeef));
    }

    #[test]
    fn narrow_write_keeps_the_neighbour_bytes() {
        let mut l = LatchRegion::new(0x100);
        l.write(0, Width::Word, 0x1122_3344).unwrap();
        l.write(1, Width::Byte, 0xff).unwrap();
        assert_eq!(l.read(0, Width::Word), Ok(0x1122_ff44));
    }

    #[test]
    fn iteration_is_sorted_by_address() {
        let mut l = LatchRegion::new(0x100);
        l.write(0x20, Width::Byte, 1).unwrap();
        l.write(0x04, Width::Byte, 2).unwrap();
        assert_eq!(l.iter().collect::<Vec<_>>(), [(0x04, 2), (0x20, 1)]);
    }

    #[test]
    fn out_of_range_fails() {
        let mut l = LatchRegion::new(0x10);
        assert!(l.write(0x0e, Width::Word, 0).is_err());
    }
}
