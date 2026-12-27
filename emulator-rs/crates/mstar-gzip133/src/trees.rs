//! Blocks: counting symbols, choosing the block type, writing it. Altered from zlib 1.3.1 `trees.c`,
//! Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler; see `NOTICE`.

use crate::huffman::{HEAP_SIZE, TreeBuilder};
use crate::static_trees::{
    BL_CODES, BL_ORDER, CtData, D_CODES, EXTRA_DBITS, EXTRA_LBITS, L_CODES, LITERALS, STATIC, STATIC_BL_DESC,
    STATIC_D_DESC, STATIC_L_DESC,
};

const STORED_BLOCK: u64 = 0;
const STATIC_TREES: u64 = 1;
const DYN_TREES: u64 = 2;

const END_BLOCK: usize = 256;
/// Repeat the previous bit length 3 to 6 times (2 bits of repeat count).
const REP_3_6: usize = 16;
/// Repeat a zero length 3 to 10 times (3 bits).
const REPZ_3_10: usize = 17;
/// Repeat a zero length 11 to 138 times (7 bits).
const REPZ_11_138: usize = 18;

/// Size of the symbol buffer; a block is ended one symbol before it is full. zlib's value for `memLevel` 9.
const LIT_BUFSIZE: usize = 0x8000;
/// How often `block_should_end` looks at a block.
const TRUNCATE_CHECK: usize = 0x1000;
/// Width of the bit buffer.
const BUF_SIZE: u32 = u64::BITS;

pub(crate) struct Trees {
    dyn_ltree: [CtData; HEAP_SIZE],
    dyn_dtree: [CtData; 2 * D_CODES + 1],
    bl_tree: [CtData; 2 * BL_CODES + 1],
    builder: TreeBuilder,
    /// The symbols of the block: a distance and a length minus 3, or distance 0 and a byte.
    sym_buf: Vec<(u16, u8)>,
    /// How many of them are matches.
    matches: usize,
    pending: Vec<u8>,
    bi_buf: u64,
    bi_valid: u32,
}

impl Trees {
    pub(crate) fn new() -> Self {
        let mut trees = Self {
            dyn_ltree: [CtData::default(); HEAP_SIZE],
            dyn_dtree: [CtData::default(); 2 * D_CODES + 1],
            bl_tree: [CtData::default(); 2 * BL_CODES + 1],
            builder: TreeBuilder::new(),
            sym_buf: Vec::with_capacity(LIT_BUFSIZE),
            matches: 0,
            pending: Vec::new(),
            bi_buf: 0,
            bi_valid: 0,
        };
        trees.init_block();
        trees
    }

    /// The finished output.
    pub(crate) fn into_pending(self) -> Vec<u8> {
        self.pending
    }

    fn init_block(&mut self) {
        for element in &mut self.dyn_ltree[..L_CODES] {
            element.code = 0;
        }
        for element in &mut self.dyn_dtree[..D_CODES] {
            element.code = 0;
        }
        for element in &mut self.bl_tree[..BL_CODES] {
            element.code = 0;
        }
        self.dyn_ltree[END_BLOCK].code = 1;
        self.builder.opt_len = 0;
        self.builder.static_len = 0;
        self.sym_buf.clear();
        self.matches = 0;
    }

    /// Record one byte; true if the block must end now. `block_len` is the input the block covers so far, without
    /// this symbol's successor bytes.
    #[inline]
    pub(crate) fn tally_lit(&mut self, c: u8, block_len: usize) -> bool {
        self.sym_buf.push((0, c));
        self.dyn_ltree[usize::from(c)].code += 1;
        self.block_should_end(block_len)
    }

    /// Record one match; `lc` is its length minus 3. Otherwise as [`Self::tally_lit`].
    #[inline]
    pub(crate) fn tally_dist(&mut self, dist: usize, lc: usize, block_len: usize) -> bool {
        self.sym_buf.push((dist as u16, lc as u8));
        self.matches += 1;
        self.dyn_ltree[usize::from(STATIC.length_code[lc]) + LITERALS + 1].code += 1;
        self.dyn_dtree[STATIC.d_code(dist - 1)].code += 1;
        self.block_should_end(block_len)
    }

    /// Not only when the buffer is full. In the stock streams a block also ends after a multiple of 4,096 symbols if
    /// fewer than half of them are matches and an estimate of its size (a byte for each symbol, 5 bits and the extra
    /// bits for each distance) is under half the input.
    /// Older releases of zlib had such a rule as a compile-time option, `TRUNCATE_BLOCK`.
    #[inline]
    fn block_should_end(&self, block_len: usize) -> bool {
        let symbols = self.sym_buf.len();
        if symbols.is_multiple_of(TRUNCATE_CHECK) && self.matches < symbols / 2 {
            let dist_bits: usize = (self.dyn_dtree.iter().zip(EXTRA_DBITS))
                .map(|(element, extra)| usize::from(element.code) * (5 + usize::from(extra)))
                .sum();
            if (symbols * 8 + dist_bits) >> 3 < block_len / 2 {
                return true;
            }
        }
        symbols == LIT_BUFSIZE - 1
    }

    /// Write the block in the shortest of the three forms and start the next one. `buf` is the input it covers, if it
    /// is still in the window; `stored_len` is its length either way.
    pub(crate) fn flush_block(&mut self, buf: Option<&[u8]>, stored_len: usize, last: bool) {
        let l_max_code = self.builder.build_tree(&mut self.dyn_ltree, &STATIC_L_DESC);
        let d_max_code = self.builder.build_tree(&mut self.dyn_dtree, &STATIC_D_DESC);
        let max_blindex = self.build_bl_tree(l_max_code, d_max_code);

        let static_lenb = (self.builder.static_len + 3 + 7) >> 3;
        let opt_lenb = ((self.builder.opt_len + 3 + 7) >> 3).min(static_lenb);
        match buf {
            // 4: the two copies of the length, 16 bits each
            Some(buf) if stored_len <= 0xFFFF && stored_len as i64 + 4 <= opt_lenb => self.stored_block(buf, last),
            _ if static_lenb == opt_lenb => {
                self.send_bits((STATIC_TREES << 1) + u64::from(last), 3);
                self.compress_block(&STATIC.ltree, &STATIC.dtree);
            }
            _ => {
                self.send_bits((DYN_TREES << 1) + u64::from(last), 3);
                self.send_all_trees(l_max_code + 1, d_max_code + 1, max_blindex + 1);
                let (ltree, dtree) = (self.dyn_ltree, self.dyn_dtree);
                self.compress_block(&ltree, &dtree);
            }
        }
        self.init_block();
        if last {
            self.bi_windup();
        }
    }

    /// Build the tree for the bit lengths of the other two; returns the last index in `BL_ORDER` that must be sent.
    fn build_bl_tree(&mut self, l_max_code: usize, d_max_code: usize) -> usize {
        let bl_tree = &mut self.bl_tree;
        for (tree, max_code) in [(&mut self.dyn_ltree[..], l_max_code), (&mut self.dyn_dtree[..], d_max_code)] {
            for_each_run(tree, max_code, |run| match run {
                Run::Lengths(len, count) => bl_tree[len].code += count,
                Run::Repeat(symbol, ..) => bl_tree[symbol].code += 1,
            });
        }
        self.builder.build_tree(&mut self.bl_tree, &STATIC_BL_DESC);
        let sent = |&rank: &usize| self.bl_tree[usize::from(BL_ORDER[rank])].len != 0;
        let max_blindex = (3..BL_CODES).rev().find(sent).unwrap_or(3).max(3);
        self.builder.opt_len += 3 * (max_blindex as i64 + 1) + 5 + 5 + 4;
        max_blindex
    }

    fn send_all_trees(&mut self, lcodes: usize, dcodes: usize, blcodes: usize) {
        self.send_bits(lcodes as u64 - 257, 5);
        self.send_bits(dcodes as u64 - 1, 5);
        self.send_bits(blcodes as u64 - 4, 4);
        for rank in &BL_ORDER[..blcodes] {
            self.send_bits(u64::from(self.bl_tree[usize::from(*rank)].len), 3);
        }
        let (mut ltree, mut dtree, bl_tree) = (self.dyn_ltree, self.dyn_dtree, self.bl_tree);
        for (tree, codes) in [(&mut ltree[..], lcodes), (&mut dtree[..], dcodes)] {
            for_each_run(tree, codes - 1, |run| match run {
                Run::Lengths(len, count) => (0..count).for_each(|_| self.send_code(bl_tree[len])),
                Run::Repeat(symbol, extra, bits) => {
                    self.send_code(bl_tree[symbol]);
                    self.send_bits(u64::from(extra), bits);
                }
            });
        }
    }

    fn stored_block(&mut self, buf: &[u8], last: bool) {
        self.send_bits((STORED_BLOCK << 1) + u64::from(last), 3);
        self.bi_windup();
        let stored_len = buf.len() as u16;
        self.pending.extend_from_slice(&stored_len.to_le_bytes());
        self.pending.extend_from_slice(&(!stored_len).to_le_bytes());
        self.pending.extend_from_slice(buf);
    }

    fn compress_block(&mut self, ltree: &[CtData], dtree: &[CtData]) {
        let sym_buf = std::mem::take(&mut self.sym_buf);
        for &(dist, lc) in &sym_buf {
            let lc = usize::from(lc);
            if dist == 0 {
                self.send_code(ltree[lc]);
                continue;
            }
            let code = usize::from(STATIC.length_code[lc]);
            self.send_code(ltree[code + LITERALS + 1]);
            self.send_bits((lc - usize::from(STATIC.base_length[code])) as u64, EXTRA_LBITS[code].into());
            let dist = usize::from(dist) - 1;
            let code = STATIC.d_code(dist);
            self.send_code(dtree[code]);
            self.send_bits((dist - usize::from(STATIC.base_dist[code])) as u64, EXTRA_DBITS[code].into());
        }
        self.send_code(ltree[END_BLOCK]);
        self.sym_buf = sym_buf; // keep the allocation
    }

    #[inline]
    fn send_code(&mut self, element: CtData) {
        self.send_bits(element.code.into(), element.len.into());
    }

    /// Append the lowest `length` bits (at most 16) of `value`, which has no others.
    #[inline]
    fn send_bits(&mut self, value: u64, length: u32) {
        self.bi_buf |= value << self.bi_valid;
        self.bi_valid += length;
        if self.bi_valid >= BUF_SIZE {
            self.pending.extend_from_slice(&self.bi_buf.to_le_bytes());
            self.bi_valid -= BUF_SIZE;
            self.bi_buf = value >> (length - self.bi_valid);
        }
    }

    /// Write out the bit buffer up to a byte boundary.
    fn bi_windup(&mut self) {
        let bytes = self.bi_valid.div_ceil(8) as usize;
        self.pending.extend_from_slice(&self.bi_buf.to_le_bytes()[..bytes]);
        self.bi_buf = 0;
        self.bi_valid = 0;
    }
}

/// A piece of the list of bit lengths, as the header of a block sends it.
enum Run {
    /// This length, this many times (at most 6), each sent as its own code.
    Lengths(usize, u16),
    /// A repeat code, its extra bits and how many of them there are.
    Repeat(usize, u16, u32),
}

/// Cut the bit lengths of `tree` into runs: what `scan_tree` (counting) and `send_tree` (sending) have in common.
fn for_each_run(tree: &mut [CtData], max_code: usize, mut emit: impl FnMut(Run)) {
    let limits = |same: bool, len: u16| {
        if len == 0 {
            (138, 3)
        } else if same {
            (6, 3)
        } else {
            (7, 4)
        }
    };
    tree[max_code + 1].len = u16::MAX; // guard: ends the last run
    let mut prevlen = None;
    let mut count = 0u16;
    let (mut max_count, mut min_count) = limits(false, tree[0].len);
    for pair in tree[..max_code + 2].windows(2) {
        let (curlen, nextlen) = (pair[0].len, pair[1].len);
        count += 1;
        if count < max_count && curlen == nextlen {
            continue;
        }
        let len = usize::from(curlen);
        if count < min_count {
            emit(Run::Lengths(len, count));
        } else if curlen != 0 {
            if prevlen != Some(curlen) {
                emit(Run::Lengths(len, 1));
                count -= 1;
            }
            emit(Run::Repeat(REP_3_6, count - 3, 2));
        } else if count <= 10 {
            emit(Run::Repeat(REPZ_3_10, count - 3, 3));
        } else {
            emit(Run::Repeat(REPZ_11_138, count - 11, 7));
        }
        count = 0;
        prevlen = Some(curlen);
        (max_count, min_count) = limits(curlen == nextlen, nextlen);
    }
}
