//! Maps regions into the 32-bit address space and routes accesses.

use crate::Region;
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::cell::Cell;

/// Handle to a region added to a [`Bus`]; one region can be mapped at several bases (the uncached DRAM alias).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RegionId(usize);

#[derive(Debug, Clone, Copy)]
struct Mapping {
    base: u32,
    size: u32,
    /// Offset into the region of the first mapped byte (for windows).
    skip: u32,
    id: RegionId,
}

/// The address decoder. Few regions (under ten), so lookup is a linear scan; the machine crate adds a fast path
/// for DRAM and the latch file once measurements ask for it.
#[derive(Default)]
pub struct Bus {
    regions: Vec<Box<dyn Region>>,
    maps: Vec<Mapping>,
    /// The mapping the last access hit: the next one is usually in it (mappings never overlap, so trying it first
    /// changes no answer).
    last: Cell<usize>,
}

impl Bus {
    /// An empty bus: every access fails with `BadAccess`.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// Takes ownership of a region. It is not reachable until [`Bus::map`] is called.
    pub fn add_region(&mut self, region: Box<dyn Region>) -> RegionId {
        self.regions.push(region);
        RegionId(self.regions.len() - 1)
    }

    /// Maps `size` bytes of region `id`, starting at region offset `skip`, at address `base`.
    ///
    /// # Errors
    /// [`EmuError::InvalidArgument`] for an unknown id, a mapping that runs past the region or past 2^32, or one that overlaps an existing mapping.
    pub fn map(&mut self, id: RegionId, base: Addr, skip: u32, size: u32) -> EmuResult<()> {
        let region = self.regions.get(id.0).ok_or_else(|| EmuError::InvalidArgument("unknown region id".into()))?;
        let end = u64::from(base.get()) + u64::from(size);
        if u64::from(skip) + u64::from(size) > u64::from(region.size()) || end > 1 << 32 {
            return Err(EmuError::InvalidArgument(format!("mapping at {base} does not fit")));
        }
        let overlaps =
            |m: &Mapping| u64::from(m.base) < end && u64::from(base.get()) < u64::from(m.base) + u64::from(m.size);
        if self.maps.iter().any(overlaps) {
            return Err(EmuError::InvalidArgument(format!("mapping at {base} overlaps another")));
        }
        self.maps.push(Mapping { base: base.get(), size, skip, id });
        Ok(())
    }

    /// Convenience: add a region and map all of it at `base`.
    ///
    /// # Errors
    /// As [`Bus::map`].
    pub fn add_mapped(&mut self, region: Box<dyn Region>, base: Addr) -> EmuResult<RegionId> {
        let size = region.size();
        let id = self.add_region(region);
        self.map(id, base, 0, size)?;
        Ok(id)
    }

    #[inline]
    fn find(&self, addr: Addr, width: Width) -> EmuResult<(usize, u32)> {
        fn probe(m: &Mapping, a: u32) -> Option<(&Mapping, u32)> {
            let off = a.wrapping_sub(m.base);
            (off < m.size).then_some((m, off))
        }
        let a = addr.get();
        let hit = match self.maps.get(self.last.get()).and_then(|m| probe(m, a)) {
            Some(hit) => Some(hit),
            None => self.maps.iter().enumerate().find_map(|(n, m)| {
                self.last.set(n);
                probe(m, a)
            }),
        };
        let (m, off) = hit.ok_or(EmuError::BadAccess { addr, width })?;
        if u64::from(off) + width.bytes() as u64 > u64::from(m.size) {
            return Err(EmuError::BadAccess { addr, width });
        }
        Ok((m.id.0, m.skip + off))
    }

    /// Loads `width` bytes at `addr`.
    ///
    /// # Errors
    /// `BadAccess` outside every mapping, or whatever the region returns.
    pub fn read(&mut self, addr: Addr, width: Width) -> EmuResult<u32> {
        let (idx, off) = self.find(addr, width)?;
        self.regions.get_mut(idx).ok_or(EmuError::BadAccess { addr, width })?.read(off, width)
    }

    /// Stores `width` bytes at `addr`.
    ///
    /// # Errors
    /// `BadAccess` outside every mapping, or whatever the region returns.
    pub fn write(&mut self, addr: Addr, width: Width, value: u32) -> EmuResult<()> {
        let (idx, off) = self.find(addr, width)?;
        self.regions.get_mut(idx).ok_or(EmuError::BadAccess { addr, width })?.write(off, width, value)
    }

    /// Side-effect-free block read from memory regions.
    ///
    /// # Errors
    /// `BadAccess` outside a mapping, or the region refuses block reads (registers).
    pub fn read_block(&self, addr: Addr, out: &mut [u8]) -> EmuResult<()> {
        let width = Width::Byte;
        let last = Addr::new(addr.get().wrapping_add(u32::try_from(out.len().saturating_sub(1)).unwrap_or(u32::MAX)));
        let (idx, off) = self.find(addr, width)?;
        self.find(last, width)?;
        self.regions.get(idx).ok_or(EmuError::BadAccess { addr, width })?.read_block(off, out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{LatchRegion, Ram, Rom};

    fn bus() -> Bus {
        let mut b = Bus::new();
        let dram = b.add_region(Box::new(Ram::new(0x1000, 0x5a)));
        b.map(dram, Addr::new(0x0), 0, 0x1000).unwrap();
        b.map(dram, Addr::new(0x8000_0000), 0, 0x1000).unwrap(); // uncached alias
        b.add_mapped(Box::new(LatchRegion::new(0x100)), Addr::new(0xa000_0000)).unwrap();
        b.add_mapped(Box::new(Rom::new(vec![0xaa; 16])), Addr::new(0xc000_0000)).unwrap();
        b
    }

    #[test]
    fn alias_shares_storage() {
        let mut b = bus();
        b.write(Addr::new(0x10), Width::Word, 0xdead_beef).unwrap();
        assert_eq!(b.read(Addr::new(0x8000_0010), Width::Word), Ok(0xdead_beef));
    }

    #[test]
    fn latch_region_is_routed() {
        let mut b = bus();
        b.write(Addr::new(0xa000_0004), Width::Half, 0x1234).unwrap();
        assert_eq!(b.read(Addr::new(0xa000_0004), Width::Half), Ok(0x1234));
    }

    #[test]
    fn unmapped_and_straddling_accesses_fail() {
        let mut b = bus();
        assert!(matches!(b.read(Addr::new(0x9000_0000), Width::Byte), Err(EmuError::BadAccess { .. })));
        assert!(b.read(Addr::new(0xfff), Width::Word).is_err());
    }

    #[test]
    fn rom_store_is_refused_through_the_bus() {
        let mut b = bus();
        assert_eq!(b.write(Addr::new(0xc000_0000), Width::Byte, 1), Err(EmuError::ReadOnlyStore(Addr::new(0))));
    }

    #[test]
    fn overlapping_maps_are_rejected() {
        let mut b = bus();
        assert!(b.add_mapped(Box::new(Ram::new(0x100, 0)), Addr::new(0x800)).is_err());
    }

    #[test]
    fn block_read_goes_through() {
        let mut b = bus();
        b.write(Addr::new(0x20), Width::Word, 0x0403_0201).unwrap();
        let mut out = [0u8; 4];
        b.read_block(Addr::new(0x20), &mut out).unwrap();
        assert_eq!(out, [1, 2, 3, 4]);
    }
}
