//! Code tables of a token list, the dynamic block header, and the block itself (or only its size in bits).

use crate::bits::Writer;
use crate::huffman::{codes, limited_lengths};
use crate::tables::{DBASE, DEXTRA, LBASE, LEXTRA, LSYM, ORDER, Tok, dsym};

/// Literal/length and distance code lengths.
#[derive(Clone)]
pub(crate) struct Code {
    pub(crate) lit: Vec<u8>,
    pub(crate) dist: Vec<u8>,
}

/// The tables of `toks`, which start at `buf[lo]`; every byte they cover keeps a literal code.
pub(crate) fn tables(buf: &[u8], lo: usize, toks: &[Tok]) -> Code {
    let (mut lf, mut df) = ([0u32; 286], [0u32; 30]);
    let mut p = lo;
    for t in toks {
        if t.dist != 0 {
            lf[257 + LSYM[usize::from(t.len)]] += 1;
            df[dsym(u32::from(t.dist))] += 1;
        } else {
            lf[usize::from(buf[p])] += 1;
        }
        p += usize::from(t.len);
    }
    lf[256] += 1;
    for &v in &buf[lo..p] {
        let f = &mut lf[usize::from(v)];
        *f = (*f).max(1);
    }
    Code { lit: limited_lengths(&lf, 15), dist: limited_lengths(&df, 15) }
}

fn used(lengths: &[u8]) -> usize {
    lengths.iter().rposition(|&n| n != 0).map_or(0, |i| i + 1)
}

fn header(code: &Code, last: bool) -> Writer {
    let nlit = used(&code.lit).max(257);
    let ndist = used(&code.dist).max(1);
    let seq: Vec<u8> = code.lit.iter().take(nlit).chain(code.dist.iter().take(ndist)).copied().collect();
    let mut rle: Vec<(u8, u32, u32)> = Vec::new();
    let mut i = 0;
    while i < seq.len() {
        let v = seq[i];
        let mut run = seq[i..].iter().take_while(|&&x| x == v).count();
        if v == 0 && run >= 3 {
            run = run.min(138);
            rle.push(if run >= 11 { (18, run as u32 - 11, 7) } else { (17, run as u32 - 3, 3) });
        } else if v != 0 && run >= 4 {
            rle.push((v, 0, 0));
            run = (run - 1).min(6);
            rle.push((16, run as u32 - 3, 2));
            run += 1;
        } else {
            rle.push((v, 0, 0));
            run = 1;
        }
        i += run;
    }
    let mut freq = [0u32; 19];
    for &(s, ..) in &rle {
        freq[usize::from(s)] += 1;
    }
    let meta = limited_lengths(&freq, 7);
    let ncode = ORDER.iter().rposition(|&s| meta[s] != 0).map_or(0, |k| k + 1).max(4);
    let mc = codes(&meta);
    let mut w = Writer::default();
    w.put(u64::from(last) | 2 << 1, 3);
    w.put(nlit as u64 - 257, 5);
    w.put(ndist as u64 - 1, 5);
    w.put(ncode as u64 - 4, 4);
    for &k in ORDER.iter().take(ncode) {
        w.put(u64::from(meta[k]), 3);
    }
    for (s, extra, bits) in rle {
        w.put(u64::from(mc[usize::from(s)]), u32::from(meta[usize::from(s)]));
        w.put(u64::from(extra), bits);
    }
    w
}

/// Bits of the tokens alone under `code` (what `encode(.., bare)` writes).
fn body_bits(buf: &[u8], mut p: usize, toks: &[Tok], code: &Code) -> usize {
    let mut n = 0;
    for t in toks {
        if t.dist != 0 {
            let (s, d) = (LSYM[usize::from(t.len)], dsym(u32::from(t.dist)));
            n += usize::from(code.lit[257 + s]) + usize::from(code.dist[d]) + (LEXTRA[s] + DEXTRA[d]) as usize;
        } else {
            n += usize::from(code.lit[usize::from(buf[p])]);
        }
        p += usize::from(t.len);
    }
    n
}

/// Bits of the whole block (the last-block flag does not change the size).
pub(crate) fn size(buf: &[u8], p: usize, toks: &[Tok], code: &Code) -> usize {
    header(code, false).n + body_bits(buf, p, toks, code) + usize::from(code.lit[256])
}

/// Header, tokens and end-of-block code; `bare`: the tokens only, inside a stock block with these tables.
pub(crate) fn encode(buf: &[u8], mut p: usize, toks: &[Tok], code: &Code, last: bool, bare: bool) -> Writer {
    let (lc, dc) = (codes(&code.lit), codes(&code.dist));
    let mut w = if bare { Writer::default() } else { header(code, last) };
    let lit = |w: &mut Writer, s: usize| w.put(u64::from(lc[s]), u32::from(code.lit[s]));
    for t in toks {
        if t.dist != 0 {
            let (s, d) = (LSYM[usize::from(t.len)], dsym(u32::from(t.dist)));
            lit(&mut w, 257 + s);
            w.put(u64::from(u32::from(t.len) - LBASE[s]), LEXTRA[s]);
            w.put(u64::from(dc[d]), u32::from(code.dist[d]));
            w.put(u64::from(u32::from(t.dist) - DBASE[d]), DEXTRA[d]);
        } else {
            lit(&mut w, usize::from(buf[p]));
        }
        p += usize::from(t.len);
    }
    if !bare {
        lit(&mut w, 256);
    }
    w
}
