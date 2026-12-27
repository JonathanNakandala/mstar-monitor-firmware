//! RFC 1951 tables, as `flashfit.py` uses them.

pub(crate) const ORDER: [usize; 19] = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];
pub(crate) const LBASE: [u32; 29] =
    [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
pub(crate) const LEXTRA: [u32; 29] =
    [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
pub(crate) const DBASE: [u32; 30] = [
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145,
    8193, 12289, 16385, 24577,
];
pub(crate) const DEXTRA: [u32; 30] =
    [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];

/// Match length (3..=258) to length code index; 0 below 3.
pub(crate) const LSYM: [usize; 259] = {
    let mut out = [0usize; 259];
    let mut i = 0;
    while i < 29 {
        let mut n = LBASE[i];
        while n < 259 && n < LBASE[i] + (1 << LEXTRA[i]) {
            out[n as usize] = i;
            n += 1;
        }
        i += 1;
    }
    out[258] = 28;
    out
};

/// The distance code of a distance 1..=32768.
pub(crate) fn dsym(d: u32) -> usize {
    DBASE.partition_point(|&b| b <= d) - 1
}

/// One token: a literal is `len == 1, dist == 0`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Tok {
    pub(crate) len: u16,
    pub(crate) dist: u16,
}

pub(crate) const LITERAL: Tok = Tok { len: 1, dist: 0 };

pub(crate) fn span(toks: &[Tok]) -> usize {
    toks.iter().map(|t| usize::from(t.len)).sum()
}
