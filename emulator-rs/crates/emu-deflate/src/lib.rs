//! An optimal-parsing DEFLATE encoder in the zopfli class, for the Dell application stream format (raw DEFLATE, wbits -15):
//! hash-chain match finder, iterated cost-model shortest-path parsing, block splitting by exact sizes, package-merge
//! length-limited Huffman codes (15, and 7 for the code-length code) and a header whose run coding is the cheapest of eight.
//!
//! Output subset (the one the stock stream uses, so any loader inflater that takes the stock stream takes it): dynamic Huffman
//! blocks only (no stored or fixed blocks), codes complete and at most 15 bits, matches 3..=258 at distance at most 32506
//! (default), blocks of at most 32767 symbols, run codes never crossing from the literal to the distance lengths, the
//! last block final, zero padding bits. Deterministic: no randomness, no threads, no hashing of addresses.
#![forbid(unsafe_code)]
// An index-heavy algorithm over tables of known size, as in `mstar-gzip133`.
#![allow(clippy::indexing_slicing)]

mod bits;
mod block;
mod header;
mod huffman;
mod inflate;
mod matches;
mod parse;
mod split;
mod tables;

pub use huffman::codes as canonical_codes;
pub use inflate::{InflateError, StreamInfo, describe, inflate, inflate_zlib};

use bits::Bits;
use block::{Freqs, plan};
use parse::Costs;
use tables::Sym;

/// Encoder settings. The defaults are what the Dell application stream was packed with.
#[derive(Clone, Debug)]
pub struct Options {
    /// Parse iterations per block and round (stops early after four without gain).
    pub iterations: u32,
    /// Split-and-reparse rounds.
    pub rounds: u32,
    /// Hash chain candidates examined per position.
    pub max_chain: usize,
    /// Largest match distance (the stock stream's is 32506).
    pub max_dist: usize,
    /// Largest block in symbols (the stock stream's is 32767).
    pub max_block_symbols: usize,
    /// Symbols per initial chunk of the splitter.
    pub chunk: usize,
    /// Split by dynamic programming over the chunks (fewest bits plus `block_pen` per block) instead of greedy merging.
    pub dp_split: bool,
    /// Fewest symbols in a block (0: no minimum; the stock stream's is 4096).
    pub min_block_symbols: usize,
    /// Loader-cost weights, in bits per symbol (0 = pure size): extra cost of a literal.
    pub lit_pen: f64,
    /// Extra cost of a match.
    pub match_pen: f64,
    /// Extra cost of a match of length 3 or 4.
    pub short_pen: f64,
    /// Extra cost of a block (the splitter only merges when the saving beats it).
    pub block_pen: f64,
}

impl Default for Options {
    fn default() -> Self {
        Self {
            iterations: 15,
            rounds: 2,
            max_chain: 2048,
            max_dist: 32506,
            max_block_symbols: 32767,
            chunk: 512,
            min_block_symbols: 0,
            dp_split: false,
            lit_pen: 0.0,
            match_pen: 0.0,
            short_pen: 0.0,
            block_pen: 0.0,
        }
    }
}

/// Size in bits plus the loader-cost weights of the symbols.
fn weighted(syms: &[Sym], opt: &Options) -> f64 {
    let (mut lits, mut mats, mut short) = (0.0, 0.0, 0.0);
    for s in syms {
        if s.dist == 0 {
            lits += 1.0;
        } else {
            mats += 1.0;
            short += f64::from(u8::from(s.val <= 4));
        }
    }
    #[allow(clippy::cast_precision_loss)] // bit counts stay far below 2^52
    let bits = plan(&Freqs::of(syms)).bits as f64;
    bits + lits * opt.lit_pen + mats * opt.match_pen + short * opt.short_pen
}

fn bytes_of(syms: &[Sym]) -> usize {
    syms.iter().map(|s| s.span()).sum()
}

/// Greedy longest-match symbols of the whole input: the seed of the first split.
fn seed(data: &[u8], m: &matches::Matches) -> Vec<Sym> {
    let (mut out, mut i) = (Vec::new(), 0);
    while i < data.len() {
        if let Some(&it) = m.at(i).last() {
            out.push(Sym::mat((it >> 16) as usize, (it & 0xFFFF) as usize));
            i += (it >> 16) as usize;
        } else {
            out.push(Sym::lit(data[i]));
            i += 1;
        }
    }
    out
}

/// Iterate the parse of `data[s..e]`, costs from the previous result, and return the best block found.
fn refine(data: &[u8], m: &matches::Matches, s: usize, e: usize, start: &[Sym], opt: &Options) -> Vec<Sym> {
    let mut best = start.to_vec();
    let mut best_bits = weighted(&best, opt);
    let mut cur = best.clone();
    let mut stale = 0;
    for _ in 0..opt.iterations {
        let costs = Costs::from_freqs(&Freqs::of(&cur), opt);
        cur = parse::optimal(data, m, s, e, &costs);
        let bits = weighted(&cur, opt);
        if bits < best_bits {
            (best, best_bits, stale) = (cur.clone(), bits, 0);
        } else {
            stale += 1;
            if stale >= 4 {
                break;
            }
        }
    }
    best
}

/// One split-and-reparse round over the current whole-input symbol sequence.
fn round(data: &[u8], m: &matches::Matches, syms: &[Sym], opt: &Options) -> Vec<Vec<Sym>> {
    let mut pos = 0;
    let blocks: Vec<Vec<Sym>> =
        split::split(syms, opt.chunk, opt.max_block_symbols, opt.block_pen, opt.min_block_symbols, opt.dp_split)
            .into_iter()
            .map(|(a, b)| {
                let n = bytes_of(&syms[a..b]);
                let blk = refine(data, m, pos, pos + n, &syms[a..b], opt);
                pos += n;
                blk
            })
            .collect();
    normalize(blocks, opt)
}

/// A reparse changes a block's symbol count (the bytes stay): cut blocks over `max_block_symbols` into equal parts and merge blocks under
/// `min_block_symbols` into their smaller neighbour (when that stays within the maximum), so the stream stays in the stock subset.
fn normalize(blocks: Vec<Vec<Sym>>, opt: &Options) -> Vec<Vec<Sym>> {
    let max = opt.max_block_symbols;
    let mut out: Vec<Vec<Sym>> = Vec::new();
    for b in blocks {
        if b.is_empty() {
            out.push(b);
            continue;
        }
        let parts = b.len().div_ceil(max).max(1);
        let each = b.len().div_ceil(parts).max(1);
        out.extend(b.chunks(each).map(<[Sym]>::to_vec));
    }
    while out.len() > 1 {
        let Some(k) = (0..out.len()).filter(|&k| out[k].len() < opt.min_block_symbols).min_by_key(|&k| out[k].len())
        else {
            break;
        };
        let fits = |j: usize| out[j].len() + out[k].len() <= max;
        let left = k.checked_sub(1).filter(|&j| fits(j));
        let right = Some(k + 1).filter(|&j| j < out.len() && fits(j));
        let Some(other) = (match (left, right) {
            (Some(a), Some(b)) => Some(if out[a].len() <= out[b].len() { a } else { b }),
            (a, b) => a.or(b),
        }) else {
            break;
        };
        let (lo, hi) = (k.min(other), k.max(other));
        let tail = out.remove(hi);
        out[lo].extend(tail);
    }
    out
}

fn total_bits(blocks: &[Vec<Sym>], opt: &Options) -> f64 {
    blocks.iter().map(|b| weighted(b, opt) + opt.block_pen).sum()
}

/// Raw DEFLATE of `data` (never empty output: an empty input is one empty final block).
#[must_use]
pub fn compress(data: &[u8], opt: &Options) -> Vec<u8> {
    let m = matches::find(data, opt.max_chain, opt.max_dist);
    let mut syms = seed(data, &m);
    let mut best: Vec<Vec<Sym>> = Vec::new();
    for _ in 0..opt.rounds.max(1) {
        let blocks = round(data, &m, &syms, opt);
        if best.is_empty() || total_bits(&blocks, opt) < total_bits(&best, opt) {
            best = blocks;
        }
        syms = best.concat();
    }
    let mut w = Bits::default();
    let n = best.len();
    for (k, blk) in best.iter().enumerate() {
        block::write(&mut w, blk, &plan(&Freqs::of(blk)), k + 1 == n);
    }
    w.finish()
}
