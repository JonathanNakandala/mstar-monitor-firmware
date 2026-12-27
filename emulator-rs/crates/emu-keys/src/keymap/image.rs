//! A read-only view of an application image placed at a run-time base address, with checked little-endian reads.

/// Run-time address of byte 0 of the extracted Dell application image (run-time address = file offset + this).
pub const DELL_APP_BASE: u32 = 0x20_3800;

/// Bytes plus the run-time address of the first byte. Every read is bounds checked and returns `None` outside.
#[derive(Clone, Copy, Debug)]
pub struct AppImage<'a> {
    bytes: &'a [u8],
    base: u32,
    big: bool,
}

impl<'a> AppImage<'a> {
    /// Wraps `bytes` that start at run-time address `base`.
    #[must_use]
    pub const fn new(bytes: &'a [u8], base: u32) -> Self {
        Self { bytes, base, big: false }
    }

    /// The same bytes read as big endian (`true`) or little endian (`false`, the default); only halfword and word reads
    /// change.
    #[must_use]
    pub const fn with_big_endian(mut self, big: bool) -> Self {
        self.big = big;
        self
    }

    /// True when halfwords and words are read big endian.
    #[must_use]
    pub const fn is_big_endian(&self) -> bool {
        self.big
    }

    /// The run-time address of byte 0.
    #[must_use]
    pub const fn base(&self) -> u32 {
        self.base
    }

    /// The run-time address one past the last byte.
    #[must_use]
    pub const fn end(&self) -> u32 {
        self.base.wrapping_add(self.bytes.len() as u32)
    }

    /// Length in bytes.
    #[must_use]
    pub const fn len(&self) -> usize {
        self.bytes.len()
    }

    /// True for an empty image.
    #[must_use]
    pub const fn is_empty(&self) -> bool {
        self.bytes.is_empty()
    }

    /// True when `addr` is a byte of the image.
    #[must_use]
    pub const fn contains(&self, addr: u32) -> bool {
        addr >= self.base && addr < self.end()
    }

    /// `len` bytes at run-time address `addr`.
    #[must_use]
    pub fn slice(&self, addr: u32, len: usize) -> Option<&'a [u8]> {
        let off = usize::try_from(addr.checked_sub(self.base)?).ok()?;
        self.bytes.get(off..off.checked_add(len)?)
    }

    /// A byte.
    #[must_use]
    pub fn u8(&self, addr: u32) -> Option<u8> {
        self.slice(addr, 1).and_then(|s| s.first().copied())
    }

    /// A halfword (little endian unless [`Self::with_big_endian`]).
    #[must_use]
    pub fn u16(&self, addr: u32) -> Option<u16> {
        let b: [u8; 2] = self.slice(addr, 2)?.try_into().ok()?;
        Some(if self.big { u16::from_be_bytes(b) } else { u16::from_le_bytes(b) })
    }

    /// A word (little endian unless [`Self::with_big_endian`]).
    #[must_use]
    pub fn u32(&self, addr: u32) -> Option<u32> {
        let b: [u8; 4] = self.slice(addr, 4)?.try_into().ok()?;
        Some(if self.big { u32::from_be_bytes(b) } else { u32::from_le_bytes(b) })
    }

    /// True for a pointer that is non-null, word aligned and inside the image.
    #[must_use]
    pub const fn is_ptr(&self, addr: u32) -> bool {
        self.is_ptr_aligned(addr, 4)
    }

    /// True for a pointer that is non-null, aligned to `align` bytes and inside the image.
    #[must_use]
    pub const fn is_ptr_aligned(&self, addr: u32, align: u32) -> bool {
        addr != 0 && addr.is_multiple_of(align) && self.contains(addr)
    }
}
