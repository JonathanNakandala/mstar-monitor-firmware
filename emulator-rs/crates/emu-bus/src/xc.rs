//! The latch byte map with the XC sub-bank window.

use crate::map::{MMIO, MMIO_SIZE};
use std::collections::BTreeMap;

/// First address of the sub-banked scaler window; the byte at this address selects the sub-bank.
pub const XC_BANK: u32 = 0xA020_5E00;
/// End (exclusive) of the window. Bytes strictly between `XC_BANK` and this are kept per sub-bank.
pub const XC_BANK_END: u32 = 0xA020_6000;

/// Read access to latched bytes, for rules and DMA engines that need register values.
pub trait LatchView {
    /// Little-endian value of `size` (1 to 4) latched bytes at `addr`; never-written bytes read 0.
    fn latched(&self, addr: u32, size: u32) -> u32;
    /// The selected XC sub-bank (the latched byte at `XC_BANK`).
    fn subbank(&self) -> u8;
}

const PAGE: usize = 256;
const WINDOW_BYTES: usize = (XC_BANK_END - XC_BANK) as usize;

#[derive(Clone)]
struct Page {
    vals: [u8; PAGE],
    present: [u64; PAGE / 64],
}

impl Page {
    fn new() -> Box<Self> {
        Box::new(Self { vals: [0; PAGE], present: [0; PAGE / 64] })
    }

    #[inline]
    fn get(&self, o: usize) -> Option<u8> {
        let here = self.present.get(o / 64).is_some_and(|w| w >> (o % 64) & 1 != 0);
        if here { self.vals.get(o).copied() } else { None }
    }

    #[inline]
    fn put(&mut self, o: usize, v: u8) {
        if let (Some(slot), Some(w)) = (self.vals.get_mut(o), self.present.get_mut(o / 64)) {
            *slot = v;
            *w |= 1 << (o % 64);
        }
    }
}

/// Written bytes in pages of 256, found by index: a load and a mask instead of a tree walk.
#[derive(Clone)]
struct Paged {
    pages: Vec<Option<Box<Page>>>,
    /// Numbers of the allocated pages, ascending: iteration skips the empty ones.
    live: Vec<usize>,
}

impl Paged {
    fn new(bytes: usize) -> Self {
        Self { pages: vec![None; bytes.div_ceil(PAGE)], live: Vec::new() }
    }

    #[inline]
    fn get(&self, i: usize) -> Option<u8> {
        self.pages.get(i / PAGE)?.as_deref()?.get(i % PAGE)
    }

    fn set(&mut self, i: usize, v: u8) {
        let n = i / PAGE;
        if let Some(slot) = self.pages.get_mut(n) {
            if slot.is_none()
                && let Err(at) = self.live.binary_search(&n)
            {
                self.live.insert(at, n);
            }
            slot.get_or_insert_with(Page::new).put(i % PAGE, v);
        }
    }

    fn clear(&mut self) {
        for n in self.live.drain(..) {
            if let Some(p) = self.pages.get_mut(n) {
                *p = None;
            }
        }
    }

    /// `(index, byte)` of every written byte, ascending.
    fn iter(&self) -> impl Iterator<Item = (usize, u8)> + '_ {
        self.live
            .iter()
            .filter_map(|n| self.pages.get(*n)?.as_deref().map(|p| (*n, p)))
            .flat_map(|(n, p)| (0..PAGE).filter_map(move |o| p.get(o).map(|v| (n * PAGE + o, v))))
    }
}

/// Where a byte lives: the register space (sub-bank 0 of the window included, its key is the plain address), the
/// window of sub-bank 1 to 255, or anywhere else (a map).
enum Loc {
    Main(usize),
    Window(usize),
    Other(u64),
}

/// Python `Bus.latch`: byte address to byte. A byte in the XC window is keyed by `address | subbank << 32`, so each of
/// the 256 sub-banks has its own copy [C, `devices.py` `_key`]. Unwritten bytes read 0. Stored as paged arrays for the
/// register space (the hot path), a map for addresses outside it; [`XcLatch::iter`] still lists key order.
#[derive(Clone)]
pub struct XcLatch {
    main: Paged,
    window: Paged,
    other: BTreeMap<u64, u8>,
    sub: u8,
}

impl Default for XcLatch {
    fn default() -> Self {
        Self {
            main: Paged::new(MMIO_SIZE as usize),
            window: Paged::new(255 * WINDOW_BYTES),
            other: BTreeMap::new(),
            sub: 0,
        }
    }
}

impl std::fmt::Debug for XcLatch {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "XcLatch({} bytes, sub-bank {:#x})", self.iter().count(), self.sub)
    }
}

impl XcLatch {
    /// An empty latch file.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    #[inline]
    fn loc(&self, byte: u32) -> Loc {
        if self.sub != 0 && XC_BANK < byte && byte < XC_BANK_END {
            return Loc::Window((usize::from(self.sub) - 1) * WINDOW_BYTES + (byte - XC_BANK) as usize);
        }
        let off = byte.wrapping_sub(MMIO.get());
        if off < MMIO_SIZE { Loc::Main(off as usize) } else { Loc::Other(u64::from(byte)) }
    }

    #[inline]
    fn byte(&self, addr: u32) -> Option<u8> {
        match self.loc(addr) {
            Loc::Main(i) => self.main.get(i),
            Loc::Window(i) => self.window.get(i),
            Loc::Other(k) => self.other.get(&k).copied(),
        }
    }

    /// True if the byte at `addr` (in the current sub-bank) was ever written.
    #[must_use]
    pub fn contains(&self, addr: u32) -> bool {
        self.byte(addr).is_some()
    }

    /// Stores the low `size` bytes of `value`, byte by byte, each keyed at the moment it is stored.
    pub fn store(&mut self, addr: u32, size: u32, value: u32) {
        for i in 0..size {
            let a = addr.wrapping_add(i);
            let v = (value >> (8 * i)) as u8;
            match self.loc(a) {
                Loc::Main(i) => self.main.set(i, v),
                Loc::Window(i) => self.window.set(i, v),
                Loc::Other(k) => {
                    self.other.insert(k, v);
                }
            }
            if a == XC_BANK {
                self.sub = v;
            }
        }
    }

    /// Latched bytes in key order: `(key, byte)`; the key is `address | subbank << 32` in the window.
    pub fn iter(&self) -> impl Iterator<Item = (u64, u8)> + '_ {
        let main = self.main.iter().map(|(i, b)| (u64::from(MMIO.get()) + i as u64, b));
        let window = self.window.iter().map(|(i, b)| {
            let (sub, off) = ((i / WINDOW_BYTES) as u64 + 1, (i % WINDOW_BYTES) as u64);
            ((u64::from(XC_BANK) + off) | (sub << 32), b)
        });
        Merge { a: main.peekable(), b: self.other.iter().map(|(k, b)| (*k, *b)).peekable() }.chain(window)
    }

    /// Drops every latched byte.
    pub fn clear(&mut self) {
        self.main.clear();
        self.window.clear();
        self.other.clear();
        self.sub = 0;
    }
}

/// Two ascending streams of distinct keys, merged ascending.
struct Merge<A: Iterator<Item = (u64, u8)>, B: Iterator<Item = (u64, u8)>> {
    a: std::iter::Peekable<A>,
    b: std::iter::Peekable<B>,
}

impl<A: Iterator<Item = (u64, u8)>, B: Iterator<Item = (u64, u8)>> Iterator for Merge<A, B> {
    type Item = (u64, u8);

    fn next(&mut self) -> Option<Self::Item> {
        match (self.a.peek(), self.b.peek()) {
            (Some(x), Some(y)) if y.0 < x.0 => self.b.next(),
            (Some(_), _) => self.a.next(),
            (None, _) => self.b.next(),
        }
    }
}

impl LatchView for XcLatch {
    #[inline]
    fn latched(&self, addr: u32, size: u32) -> u32 {
        (0..size).fold(0, |v, i| v | u32::from(self.byte(addr.wrapping_add(i)).unwrap_or(0)) << (8 * i))
    }

    #[inline]
    fn subbank(&self) -> u8 {
        self.sub
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn key_order_matches_the_python_keys() {
        let mut l = XcLatch::new();
        l.store(0x10, 1, 7); // outside the register space, before it
        l.store(0xa000_0001, 1, 1);
        l.store(0xa020_5e05, 1, 5); // sub-bank 0 window byte: plain key
        l.store(0xb000_0000, 1, 9); // outside, after
        l.store(XC_BANK, 1, 3);
        l.store(0xa020_5e05, 1, 6); // sub-bank 3: key | 3 << 32
        l.store(XC_BANK, 1, 0);
        let keys: Vec<_> = l.iter().collect();
        assert_eq!(
            keys,
            [(0x10, 7), (0xa000_0001, 1), (0xa020_5e00, 0), (0xa020_5e05, 5), (0xb000_0000, 9), (0x3_a020_5e05, 6)]
        );
    }

    #[test]
    fn a_wide_store_keys_each_byte_when_it_is_stored() {
        let mut l = XcLatch::new();
        l.store(XC_BANK - 1, 4, 0x0201_0203); // byte at XC_BANK = 0x02 selects sub-bank 2 for the next bytes
        assert_eq!(l.subbank(), 2);
        assert!(l.iter().any(|(k, b)| k == 0xa020_5e01 | 2 << 32 && b == 0x01));
        assert!(l.iter().all(|(k, _)| k != 0xa020_5e01));
    }
}
