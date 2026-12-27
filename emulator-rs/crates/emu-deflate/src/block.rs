//! One dynamic Huffman block: symbol statistics, the cheapest tree and header (raw or run-smoothed counts), exact size, writer.

use crate::bits::Bits;
use crate::header::{self, Header};
use crate::huffman;
use crate::tables::{CL_ORDER, DIST_EXTRA, DIST_SYMS, EOB, LEN_BASE, LEN_EXTRA, LIT_SYMS, Sym, dist_code, len_code};

/// Symbol counts of a block (the end-of-block symbol is not included; `plan` adds it).
#[derive(Clone)]
pub(crate) struct Freqs {
    pub(crate) lit: [u32; LIT_SYMS],
    pub(crate) dist: [u32; DIST_SYMS],
}

impl Freqs {
    pub(crate) fn new() -> Self {
        Self { lit: [0; LIT_SYMS], dist: [0; DIST_SYMS] }
    }

    pub(crate) fn of(syms: &[Sym]) -> Self {
        let mut f = Self::new();
        for s in syms {
            if s.dist == 0 {
                f.lit[usize::from(s.val)] += 1;
            } else {
                f.lit[257 + len_code(usize::from(s.val))] += 1;
                f.dist[dist_code(usize::from(s.dist))] += 1;
            }
        }
        f
    }

    pub(crate) fn add(&mut self, o: &Self) {
        self.lit.iter_mut().zip(&o.lit).for_each(|(a, b)| *a += b);
        self.dist.iter_mut().zip(&o.dist).for_each(|(a, b)| *a += b);
    }
}

/// The chosen codes of a block and its exact size in bits (3 header bits, tree header, symbols, end of block).
pub(crate) struct Plan {
    pub(crate) lit_len: Vec<u8>,
    pub(crate) dist_len: Vec<u8>,
    pub(crate) hlit: usize,
    pub(crate) hdist: usize,
    pub(crate) header: Header,
    pub(crate) bits: u64,
}

/// Run-length friendly smoothing of the counts a code is built from (zopfli's idea): similar neighbours get equal counts so the
/// lengths repeat. Used symbols stay used.
fn smooth(counts: &[u32]) -> Vec<u32> {
    let mut c = counts.to_vec();
    let length = c.iter().rposition(|&x| x > 0).map_or(0, |p| p + 1);
    if length == 0 {
        return c;
    }
    let mut good = vec![false; length];
    let (mut symbol, mut stride) = (c[0], 0usize);
    for i in 0..=length {
        if i == length || c[i] != symbol {
            if (symbol == 0 && stride >= 5) || (symbol != 0 && stride >= 7) {
                good[i - stride..i].iter_mut().for_each(|g| *g = true);
            }
            stride = 1;
            if i != length {
                symbol = c[i];
            }
        } else {
            stride += 1;
        }
    }
    let (mut stride, mut limit, mut sum) = (0usize, c[0], 0u32);
    for i in 0..=length {
        if i == length || good[i] || c[i].abs_diff(limit) >= 4 {
            if stride >= 4 || (stride >= 3 && sum == 0) {
                let n = stride as u32;
                let count = if sum == 0 { 0 } else { ((sum + n / 2) / n).max(1) };
                c[i - stride..i].iter_mut().for_each(|x| *x = count);
            }
            stride = 0;
            sum = 0;
            limit = if i + 3 < length {
                (c[i] + c[i + 1] + c[i + 2] + c[i + 3] + 2) / 4
            } else if i < length {
                c[i]
            } else {
                0
            };
        }
        stride += 1;
        if i != length {
            sum += c[i];
        }
    }
    c
}

fn tree(counts: &[u32]) -> Vec<u8> {
    let mut adj = counts.to_vec();
    header::pad_to_two(&mut adj);
    huffman::lengths(&adj, 15)
}

fn data_bits(f: &Freqs, lit_len: &[u8], dist_len: &[u8]) -> u64 {
    let mut bits = 0u64;
    for (i, &n) in f.lit.iter().enumerate() {
        let extra = if i > EOB { u64::from(LEN_EXTRA[i - 257]) } else { 0 };
        bits += u64::from(n) * (u64::from(lit_len[i]) + extra);
    }
    for (i, &n) in f.dist.iter().enumerate() {
        bits += u64::from(n) * (u64::from(dist_len[i]) + u64::from(DIST_EXTRA[i]));
    }
    bits
}

/// The cheapest plan for these counts.
pub(crate) fn plan(freq: &Freqs) -> Plan {
    let mut f = freq.clone();
    f.lit[EOB] += 1;
    let (lit_sm, dist_sm) = (smooth(&f.lit), smooth(&f.dist));
    let lits = [tree(&f.lit), tree(&lit_sm)];
    let dists = [tree(&f.dist), tree(&dist_sm)];
    let mut best: Option<Plan> = None;
    for lit_len in &lits {
        for dist_len in &dists {
            let hlit = lit_len.iter().rposition(|&l| l > 0).map_or(257, |p| (p + 1).max(257));
            let hdist = dist_len.iter().rposition(|&l| l > 0).map_or(1, |p| (p + 1).max(1));
            let header = header::best(&lit_len[..hlit], &dist_len[..hdist]);
            let bits = 3 + header.bits + data_bits(&f, lit_len, dist_len);
            if best.as_ref().is_none_or(|b| bits < b.bits) {
                best = Some(Plan { lit_len: lit_len.clone(), dist_len: dist_len.clone(), hlit, hdist, header, bits });
            }
        }
    }
    best.unwrap_or_else(unreachable_plan)
}

fn unreachable_plan() -> Plan {
    Plan { lit_len: vec![], dist_len: vec![], hlit: 257, hdist: 1, header: header::best(&[1, 1], &[1, 1]), bits: 0 }
}

/// Write one dynamic block (BFINAL = `last`).
pub(crate) fn write(w: &mut Bits, syms: &[Sym], p: &Plan, last: bool) {
    w.put(u32::from(last) | 2 << 1, 3);
    w.put((p.hlit - 257) as u32, 5);
    w.put((p.hdist - 1) as u32, 5);
    w.put((p.header.hclen - 4) as u32, 4);
    for &s in &CL_ORDER[..p.header.hclen] {
        w.put(u32::from(p.header.cl_len[s]), 3);
    }
    let cl_codes = huffman::codes(&p.header.cl_len);
    for it in &p.header.items {
        let s = usize::from(it.sym);
        w.put(u32::from(cl_codes[s]), u32::from(p.header.cl_len[s]));
        w.put(u32::from(it.extra), u32::from(it.extra_bits));
    }
    let (lit_codes, dist_codes) = (huffman::codes(&p.lit_len), huffman::codes(&p.dist_len));
    for s in syms {
        if s.dist == 0 {
            let i = usize::from(s.val);
            w.put(u32::from(lit_codes[i]), u32::from(p.lit_len[i]));
        } else {
            let lc = len_code(usize::from(s.val));
            w.put(u32::from(lit_codes[257 + lc]), u32::from(p.lit_len[257 + lc]));
            w.put(u32::from(s.val - LEN_BASE[lc]), u32::from(LEN_EXTRA[lc]));
            let dc = dist_code(usize::from(s.dist));
            w.put(u32::from(dist_codes[dc]), u32::from(p.dist_len[dc]));
            w.put(u32::from(s.dist - crate::tables::DIST_BASE[dc]), u32::from(DIST_EXTRA[dc]));
        }
    }
    w.put(u32::from(lit_codes[EOB]), u32::from(p.lit_len[EOB]));
}
