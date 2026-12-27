//! Byte-addressed memories.

use crate::Region;
use emu_core::{Addr, EmuError, EmuResult, Width};

const PAGE_BITS: u32 = 12;
const PAGE: usize = 1 << PAGE_BITS;

/// Read-write memory, allocated by 4 KiB page on first write. Never-written bytes read as `fill`, so a 256 MiB
/// DRAM costs only what the firmware touches (the research measured 27 MB against 268 MB [I]).
#[derive(Debug, Clone)]
pub struct Ram {
    size: u32,
    fill: u8,
    pages: Vec<Option<Box<[u8; PAGE]>>>,
}

impl Ram {
    /// A memory of `size` bytes that reads `fill` until written.
    #[must_use]
    pub fn new(size: u32, fill: u8) -> Self {
        let pages = (size as usize).div_ceil(PAGE);
        Self { size, fill, pages: vec![None; pages] }
    }

    fn bad(offset: u32, width: Width) -> EmuError {
        EmuError::BadAccess { addr: Addr::new(offset), width }
    }

    fn byte(&self, offset: u32) -> u8 {
        match self.pages.get((offset >> PAGE_BITS) as usize) {
            Some(Some(page)) => page.get(offset as usize % PAGE).copied().unwrap_or(self.fill),
            _ => self.fill,
        }
    }

    fn set_byte(&mut self, offset: u32, value: u8) {
        let fill = self.fill;
        if let Some(slot) = self.pages.get_mut((offset >> PAGE_BITS) as usize) {
            let page = slot.get_or_insert_with(|| Box::new([fill; PAGE]));
            if let Some(b) = page.get_mut(offset as usize % PAGE) {
                *b = value;
            }
        }
    }

    fn check(&self, offset: u32, len: usize) -> bool {
        u64::from(offset) + len as u64 <= u64::from(self.size)
    }

    /// Number of pages that have been written (for tests and memory reports).
    #[must_use]
    pub fn resident_pages(&self) -> usize {
        self.pages.iter().filter(|p| p.is_some()).count()
    }

    /// Size of a page in bytes (machine snapshots copy whole pages).
    pub const PAGE_SIZE: usize = PAGE;

    /// Number of pages the memory is made of (written or not).
    #[must_use]
    pub fn page_count(&self) -> usize {
        self.pages.len()
    }

    /// The value never-written bytes read as.
    #[must_use]
    pub fn fill(&self) -> u8 {
        self.fill
    }

    /// The bytes of page `index` if it was ever written (`None`: the whole page still reads as the fill).
    #[must_use]
    pub fn page(&self, index: usize) -> Option<&[u8]> {
        match self.pages.get(index) {
            Some(Some(page)) => Some(page.as_slice()),
            _ => None,
        }
    }

    /// Indices of the pages that were written, ascending.
    pub fn resident(&self) -> impl Iterator<Item = usize> + '_ {
        self.pages.iter().enumerate().filter(|(_, p)| p.is_some()).map(|(i, _)| i)
    }

    /// Forgets every write: all bytes read as the fill again.
    pub fn clear(&mut self) {
        self.pages.iter_mut().for_each(|p| *p = None);
    }

    /// Puts a whole page back (snapshot restore).
    ///
    /// # Errors
    /// [`EmuError::InvalidArgument`] for an index past the end or data that is not one page long.
    pub fn set_page(&mut self, index: usize, data: &[u8]) -> EmuResult<()> {
        let page: Box<[u8; PAGE]> = Box::new(
            <[u8; PAGE]>::try_from(data).map_err(|_| EmuError::InvalidArgument("a page is 4096 bytes".into()))?,
        );
        let slot = self
            .pages
            .get_mut(index)
            .ok_or_else(|| EmuError::InvalidArgument(format!("page {index} is past the end of the memory")))?;
        *slot = Some(page);
        Ok(())
    }
}

impl Region for Ram {
    fn size(&self) -> u32 {
        self.size
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        if !self.check(offset, width.bytes()) {
            return Err(Self::bad(offset, width));
        }
        let (at, n) = (offset as usize % PAGE, width.bytes());
        if let Some(Some(page)) = self.pages.get((offset >> PAGE_BITS) as usize)
            && let Some(v) = page.get(at..at + n).and_then(|s| width.read_le(s))
        {
            return Ok(v);
        }
        Ok((0..width.bytes() as u32).fold(0, |v, i| v | u32::from(self.byte(offset + i)) << (8 * i)))
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        if !self.check(offset, width.bytes()) {
            return Err(Self::bad(offset, width));
        }
        let (at, n) = (offset as usize % PAGE, width.bytes());
        if let Some(Some(page)) = self.pages.get_mut((offset >> PAGE_BITS) as usize)
            && let Some(dst) = page.get_mut(at..at + n)
        {
            dst.copy_from_slice(value.to_le_bytes().get(..n).unwrap_or_default());
            return Ok(());
        }
        for i in 0..width.bytes() as u32 {
            self.set_byte(offset + i, (value >> (8 * i)) as u8);
        }
        Ok(())
    }

    fn read_block(&self, offset: u32, out: &mut [u8]) -> EmuResult<()> {
        if !self.check(offset, out.len()) {
            return Err(Self::bad(offset, Width::Byte));
        }
        let (mut at, mut done) = (offset as usize, 0);
        while done < out.len() {
            let (inside, n) = (at % PAGE, (PAGE - at % PAGE).min(out.len() - done));
            let Some(dst) = out.get_mut(done..done + n) else { break };
            match self.pages.get(at >> PAGE_BITS) {
                Some(Some(page)) => dst.copy_from_slice(page.get(inside..inside + n).unwrap_or_default()),
                _ => dst.fill(self.fill),
            }
            (at, done) = (at + n, done + n);
        }
        Ok(())
    }

    fn write_block(&mut self, offset: u32, data: &[u8]) -> EmuResult<()> {
        if !self.check(offset, data.len()) {
            return Err(Self::bad(offset, Width::Byte));
        }
        for (i, b) in data.iter().enumerate() {
            self.set_byte(offset + i as u32, *b);
        }
        Ok(())
    }
}

/// Read-only memory (the flash image). Stores fail with [`EmuError::ReadOnlyStore`].
#[derive(Debug, Clone)]
pub struct Rom {
    data: Vec<u8>,
}

impl Rom {
    /// Wraps an image.
    #[must_use]
    pub fn new(data: Vec<u8>) -> Self {
        Self { data }
    }
}

impl Region for Rom {
    fn size(&self) -> u32 {
        u32::try_from(self.data.len()).unwrap_or(u32::MAX)
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        let bad = || EmuError::BadAccess { addr: Addr::new(offset), width };
        let at = offset as usize;
        width.read_le(self.data.get(at..).ok_or_else(bad)?).ok_or_else(bad)
    }

    fn write(&mut self, offset: u32, _width: Width, _value: u32) -> EmuResult<()> {
        Err(EmuError::ReadOnlyStore(Addr::new(offset)))
    }

    fn read_block(&self, offset: u32, out: &mut [u8]) -> EmuResult<()> {
        let at = offset as usize;
        let src = self
            .data
            .get(at..at + out.len())
            .ok_or(EmuError::BadAccess { addr: Addr::new(offset), width: Width::Byte })?;
        out.copy_from_slice(src);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    #[test]
    fn unwritten_memory_reads_fill_and_allocates_nothing() {
        let mut ram = Ram::new(0x1000_0000, 0x5a);
        assert_eq!(ram.read(0x0123_4567, Width::Word), Ok(0x5a5a_5a5a));
        assert_eq!(ram.resident_pages(), 0);
    }

    #[test]
    fn write_is_little_endian_and_touches_one_page() {
        let mut ram = Ram::new(0x10000, 0);
        ram.write(0x10, Width::Word, 0x1122_3344).unwrap();
        assert_eq!(ram.read(0x10, Width::Byte), Ok(0x44));
        assert_eq!(ram.read(0x11, Width::Half), Ok(0x2233));
        assert_eq!(ram.resident_pages(), 1);
    }

    #[test]
    fn access_across_a_page_boundary_works() {
        let mut ram = Ram::new(0x10000, 0);
        ram.write(0xffe, Width::Word, 0xaabb_ccdd).unwrap();
        assert_eq!(ram.read(0xffe, Width::Word), Ok(0xaabb_ccdd));
        assert_eq!(ram.resident_pages(), 2);
    }

    #[test]
    fn out_of_range_is_an_error_not_a_panic() {
        let mut ram = Ram::new(0x100, 0);
        assert!(ram.read(0xfe, Width::Word).is_err());
        assert!(ram.write(0x100, Width::Byte, 1).is_err());
        assert!(ram.read(u32::MAX, Width::Word).is_err());
    }

    #[test]
    fn rom_refuses_stores() {
        let mut rom = Rom::new(vec![1, 2, 3, 4]);
        assert_eq!(rom.read(0, Width::Word), Ok(0x0403_0201));
        assert_eq!(rom.write(0, Width::Byte, 9), Err(EmuError::ReadOnlyStore(Addr::new(0))));
        assert!(rom.read(2, Width::Word).is_err());
    }

    proptest! {
        #[test]
        fn write_then_read_returns_the_value(off in 0u32..0xfff0, v: u32) {
            let mut ram = Ram::new(0x10000, 0x5a);
            ram.write(off, Width::Word, v).unwrap();
            prop_assert_eq!(ram.read(off, Width::Word), Ok(v));
            let mut block = [0u8; 4];
            ram.read_block(off, &mut block).unwrap();
            prop_assert_eq!(u32::from_le_bytes(block), v);
        }
    }
}
