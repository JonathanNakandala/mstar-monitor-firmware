//! New blocks for a window: two parses to seed, block splitting by merging, then iterated parses per block.

use crate::block::{Code, size, tables};
use crate::lz::{matches, parse};
use crate::tables::{Tok, span};

const MAX_SYMBOLS: usize = 32000;
const CHUNK: usize = 1024;
const ITERATIONS: usize = 3;

/// One new block: where its tokens start, the tokens and its tables.
#[derive(Clone)]
pub(crate) struct Block {
    pub(crate) at: usize,
    pub(crate) toks: Vec<Tok>,
    pub(crate) code: Code,
}

/// Code lengths as parse costs; symbols without a code cost `absent`.
pub(crate) fn costs(lengths: &[u8], absent: u64) -> Vec<u64> {
    lengths.iter().map(|&n| if n == 0 { absent } else { u64::from(n) }).collect()
}

fn part_size(buf: &[u8], at: usize, toks: &[Tok]) -> usize {
    size(buf, at, toks, &tables(buf, at, toks))
}

/// The tokens cut into chunks, then the pair that saves most is merged while any pair saves (or costs nothing).
fn split(buf: &[u8], lo: usize, toks: &[Tok]) -> Vec<Vec<Tok>> {
    let mut parts: Vec<Vec<Tok>> = toks.chunks(CHUNK).map(<[Tok]>::to_vec).collect();
    let mut starts = Vec::with_capacity(parts.len());
    let mut p = lo;
    for part in &parts {
        starts.push(p);
        p += span(part);
    }
    let mut sizes: Vec<usize> = starts.iter().zip(&parts).map(|(&a, t)| part_size(buf, a, t)).collect();
    let gain = |k: usize, parts: &[Vec<Tok>], starts: &[usize], sizes: &[usize]| -> (i64, usize) {
        if parts[k].len() + parts[k + 1].len() > MAX_SYMBOLS {
            return (-1, 0);
        }
        let n = part_size(buf, starts[k], &[&parts[k][..], &parts[k + 1][..]].concat());
        ((sizes[k] + sizes[k + 1]) as i64 - n as i64, n)
    };
    let mut gains: Vec<(i64, usize)> =
        (0..parts.len().saturating_sub(1)).map(|k| gain(k, &parts, &starts, &sizes)).collect();
    while !gains.is_empty() {
        let mut k = 0;
        for x in 1..gains.len() {
            if gains[x].0 > gains[k].0 {
                k = x;
            }
        }
        if gains[k].0 < 0 {
            break;
        }
        let tail = parts.remove(k + 1);
        parts[k].extend(tail);
        sizes[k] = gains[k].1;
        sizes.remove(k + 1);
        starts.remove(k + 1);
        gains.remove(k);
        for x in [k.checked_sub(1), Some(k)].into_iter().flatten() {
            if x < gains.len() {
                gains[x] = gain(x, &parts, &starts, &sizes);
            }
        }
    }
    parts
}

/// Blocks for `buf[lo..hi]`.
pub(crate) fn optimal(buf: &[u8], lo: usize, hi: usize) -> Vec<Block> {
    let cand = matches(buf, lo, hi, 128);
    let mut fixed = vec![8u64; 256];
    fixed.resize(286, 7);
    let toks = parse(buf, lo, hi, &cand, &fixed, &[5; 30]);
    let code = tables(buf, lo, &toks);
    let toks = parse(buf, lo, hi, &cand, &costs(&code.lit, 13), &costs(&code.dist, 13));
    let mut out = Vec::new();
    let mut p = lo;
    for part in split(buf, lo, &toks) {
        let end = p + span(&part);
        out.push(refine(buf, p, end, part, &cand.clipped(p - lo, end - lo)));
        p = end;
    }
    out
}

fn refine(buf: &[u8], p: usize, end: usize, mut part: Vec<Tok>, sub: &crate::lz::Matches) -> Block {
    let mut code = tables(buf, p, &part);
    let mut best = (size(buf, p, &part, &code), Block { at: p, toks: part.clone(), code: code.clone() });
    // The Python loop also parses once more after the last table; that result is never used.
    for _ in 1..ITERATIONS {
        part = parse(buf, p, end, sub, &costs(&code.lit, 13), &costs(&code.dist, 13));
        code = tables(buf, p, &part);
        let n = size(buf, p, &part, &code);
        if n < best.0 {
            best = (n, Block { at: p, toks: part.clone(), code: code.clone() });
        }
    }
    best.1
}
