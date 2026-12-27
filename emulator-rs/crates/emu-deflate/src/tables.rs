//! RFC 1951 tables and the symbol type shared by the parser and the writer.

pub(crate) const LEN_BASE: [u16; 29] =
    [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
pub(crate) const LEN_EXTRA: [u8; 29] =
    [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
pub(crate) const DIST_BASE: [u16; 30] = [
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145,
    8193, 12289, 16385, 24577,
];
pub(crate) const DIST_EXTRA: [u8; 30] =
    [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
pub(crate) const CL_ORDER: [usize; 19] = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

pub(crate) const MAX_MATCH: usize = 258;
pub(crate) const MIN_MATCH: usize = 3;
pub(crate) const EOB: usize = 256;
pub(crate) const LIT_SYMS: usize = 286;
pub(crate) const DIST_SYMS: usize = 30;

/// Index (0..29) of the length code of a match length 3..=258.
pub(crate) fn len_code(len: usize) -> usize {
    LEN_BASE.partition_point(|&b| usize::from(b) <= len) - 1
}

/// Index (0..30) of the distance code of a distance 1..=32768.
pub(crate) fn dist_code(dist: usize) -> usize {
    DIST_BASE.partition_point(|&b| usize::from(b) <= dist) - 1
}

/// One LZ77 symbol: a literal (`dist == 0`, `val` the byte) or a match (`val` the length, `dist` the distance).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Sym {
    pub(crate) val: u16,
    pub(crate) dist: u16,
}

impl Sym {
    pub(crate) fn lit(b: u8) -> Self {
        Self { val: u16::from(b), dist: 0 }
    }
    pub(crate) fn mat(len: usize, dist: usize) -> Self {
        Self { val: len as u16, dist: dist as u16 }
    }
    /// Bytes of input this symbol covers.
    pub(crate) fn span(self) -> usize {
        if self.dist == 0 { 1 } else { usize::from(self.val) }
    }
}
