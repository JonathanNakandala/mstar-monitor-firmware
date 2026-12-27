//! Constant tables. Altered from zlib 1.3.1 `trees.c` (`tr_static_init` and the descriptors) and `deflate.h`,
//! Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler; see `NOTICE`.

/// Shortest and longest match DEFLATE can code.
pub(crate) const MIN_MATCH: usize = 3;
pub(crate) const MAX_MATCH: usize = 258;

/// Number of length codes, without the end-of-block code.
const LENGTH_CODES: usize = 29;
/// Number of literal bytes.
pub(crate) const LITERALS: usize = 256;
/// Number of literal and length codes, with the end-of-block code.
pub(crate) const L_CODES: usize = LITERALS + 1 + LENGTH_CODES;
/// Number of distance codes.
pub(crate) const D_CODES: usize = 30;
/// Number of codes used to send the bit lengths.
pub(crate) const BL_CODES: usize = 19;
/// No code is longer than this.
pub(crate) const MAX_BITS: usize = 15;
/// No bit length code is longer than this.
const MAX_BL_BITS: usize = 7;

pub(crate) const EXTRA_LBITS: [u8; LENGTH_CODES] =
    [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
pub(crate) const EXTRA_DBITS: [u8; D_CODES] =
    [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
const EXTRA_BLBITS: [u8; BL_CODES] = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 3, 7];
/// The bit length codes in the order they are sent: the least likely ones last, so that they can be left out.
pub(crate) const BL_ORDER: [u8; BL_CODES] = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

/// One tree element. While a tree is built, `code` holds the frequency and `len` the father node, as in zlib's unions.
#[derive(Clone, Copy, Default)]
pub(crate) struct CtData {
    pub(crate) code: u16,
    pub(crate) len: u16,
}

/// What does not change about one of the three trees.
pub(crate) struct StaticTreeDesc {
    /// The fixed tree of the same kind, if there is one.
    pub(crate) static_tree: Option<&'static [CtData]>,
    pub(crate) extra_bits: &'static [u8],
    /// The first code that has extra bits.
    pub(crate) extra_base: usize,
    /// Number of codes.
    pub(crate) elems: usize,
    pub(crate) max_length: usize,
}

pub(crate) static STATIC_L_DESC: StaticTreeDesc = StaticTreeDesc {
    static_tree: Some(&STATIC.ltree),
    extra_bits: &EXTRA_LBITS,
    extra_base: LITERALS + 1,
    elems: L_CODES,
    max_length: MAX_BITS,
};
pub(crate) static STATIC_D_DESC: StaticTreeDesc = StaticTreeDesc {
    static_tree: Some(&STATIC.dtree),
    extra_bits: &EXTRA_DBITS,
    extra_base: 0,
    elems: D_CODES,
    max_length: MAX_BITS,
};
pub(crate) static STATIC_BL_DESC: StaticTreeDesc = StaticTreeDesc {
    static_tree: None,
    extra_bits: &EXTRA_BLBITS,
    extra_base: 0,
    elems: BL_CODES,
    max_length: MAX_BL_BITS,
};

/// The fixed trees and the maps from lengths and distances to codes.
pub(crate) struct StaticTables {
    /// Two more than `L_CODES`: codes 286 and 287 are never used but take part in the code assignment.
    pub(crate) ltree: [CtData; L_CODES + 2],
    pub(crate) dtree: [CtData; D_CODES],
    /// Match length minus 3 to length code.
    pub(crate) length_code: [u8; MAX_MATCH - MIN_MATCH + 1],
    pub(crate) base_length: [u8; LENGTH_CODES],
    /// The first half is indexed by the distance, the second by the distance divided by 128 (see `d_code`).
    dist_code: [u8; 512],
    pub(crate) base_dist: [u16; D_CODES],
}

pub(crate) static STATIC: StaticTables = tr_static_init();

impl StaticTables {
    /// The code of a match distance; `dist` is the distance minus 1.
    #[inline]
    pub(crate) fn d_code(&self, dist: usize) -> usize {
        usize::from(if dist < 256 { self.dist_code[dist] } else { self.dist_code[256 + (dist >> 7)] })
    }
}

/// The first `len` bits of `code` in reverse order.
pub(crate) const fn bi_reverse(code: u16, len: u16) -> u16 {
    code.reverse_bits() >> (16 - len)
}

/// The first code of every bit length, from the number of codes of each length.
pub(crate) const fn next_codes(bl_count: &[u16; MAX_BITS + 1]) -> [u16; MAX_BITS + 1] {
    let mut next_code = [0u16; MAX_BITS + 1];
    let mut code = 0u16;
    let mut bits = 1;
    while bits <= MAX_BITS {
        code = code.wrapping_add(bl_count[bits - 1]) << 1;
        next_code[bits] = code;
        bits += 1;
    }
    next_code
}

const fn tr_static_init() -> StaticTables {
    let (ltree, dtree) = static_codes();
    let (length_code, base_length) = length_codes();
    let (dist_code, base_dist) = dist_codes();
    StaticTables { ltree, dtree, length_code, base_length, dist_code, base_dist }
}

const fn length_codes() -> ([u8; MAX_MATCH - MIN_MATCH + 1], [u8; LENGTH_CODES]) {
    let mut length_code = [0u8; MAX_MATCH - MIN_MATCH + 1];
    let mut base_length = [0u8; LENGTH_CODES];
    let mut length = 0;
    let mut code = 0;
    while code < LENGTH_CODES - 1 {
        base_length[code] = length as u8;
        let end = length + (1 << EXTRA_LBITS[code]);
        while length < end {
            length_code[length] = code as u8;
            length += 1;
        }
        code += 1;
    }
    // length 258 could also be code 284 with 5 extra bits; the last code is the shorter way
    length_code[length - 1] = code as u8;
    base_length[code] = (length - 1) as u8; // zlib has 0 here and tests for "no extra bits" instead
    (length_code, base_length)
}

const fn dist_codes() -> ([u8; 512], [u16; D_CODES]) {
    let mut dist_code = [0u8; 512];
    let mut base_dist = [0u16; D_CODES];
    let mut dist = 0;
    let mut code = 0;
    while code < 16 {
        base_dist[code] = dist as u16;
        let end = dist + (1 << EXTRA_DBITS[code]);
        while dist < end {
            dist_code[dist] = code as u8;
            dist += 1;
        }
        code += 1;
    }
    dist >>= 7; // from here on distances are counted in units of 128
    while code < D_CODES {
        base_dist[code] = (dist << 7) as u16;
        let end = dist + (1 << (EXTRA_DBITS[code] - 7));
        while dist < end {
            dist_code[256 + dist] = code as u8;
            dist += 1;
        }
        code += 1;
    }
    (dist_code, base_dist)
}

const fn static_codes() -> ([CtData; L_CODES + 2], [CtData; D_CODES]) {
    let mut ltree = [CtData { code: 0, len: 0 }; L_CODES + 2];
    let mut bl_count = [0u16; MAX_BITS + 1];
    let mut n = 0;
    while n < L_CODES + 2 {
        let len = match n {
            0..=143 | 280.. => 8,
            144..=255 => 9,
            256..=279 => 7,
        };
        ltree[n].len = len;
        bl_count[len as usize] += 1;
        n += 1;
    }
    let mut next_code = next_codes(&bl_count);
    n = 0;
    while n < L_CODES + 2 {
        let len = ltree[n].len;
        ltree[n].code = bi_reverse(next_code[len as usize], len);
        next_code[len as usize] += 1;
        n += 1;
    }
    let mut dtree = [CtData { code: 0, len: 5 }; D_CODES];
    n = 0;
    while n < D_CODES {
        dtree[n].code = bi_reverse(n as u16, 5);
        n += 1;
    }
    (ltree, dtree)
}
