//! Make blocks exactly `slack` bits longer by writing matches (partly) as literals.

use crate::Error;
use crate::optimal::Block;
use crate::tables::{DEXTRA, LEXTRA, LITERAL, LSYM, Tok, dsym};

/// One way to lengthen a token: keep a match of `keep` bytes (0: none), then `nlit` literals.
#[derive(Clone, Copy)]
struct Alt {
    extra: usize,
    keep: u16,
    nlit: u16,
}

/// A token that can be lengthened, in stream order.
struct Choice {
    block: usize,
    token: usize,
    dist: u16,
    alts: Vec<Alt>,
}

fn options(buf: &[u8], blocks: &[Block]) -> Vec<Choice> {
    let mut out = Vec::new();
    for (bi, b) in blocks.iter().enumerate() {
        let (lit, dist) = (&b.code.lit, &b.code.dist);
        let mut p = b.at;
        for (ti, &Tok { len, dist: d }) in b.toks.iter().enumerate() {
            let length = usize::from(len);
            if d != 0 {
                let (s, t) = (LSYM[length], dsym(u32::from(d)));
                let tail = usize::from(dist[t]) + DEXTRA[t] as usize;
                let old = usize::from(lit[257 + s]) + LEXTRA[s] as usize + tail;
                // tail_bits[k] = literal bits of bytes k..; codeless[k] = how many of those have no literal code
                let bytes = &buf[p..p + length];
                let mut bits = vec![0usize; length + 1];
                let mut codeless = vec![0usize; length + 1];
                for k in (0..length).rev() {
                    let n = lit[usize::from(bytes[k])];
                    bits[k] = bits[k + 1] + usize::from(n);
                    codeless[k] = codeless[k + 1] + usize::from(n == 0);
                }
                let mut alts: Vec<Alt> = Vec::new();
                let parts = (3..length.min(40)).map(|n| (n, length - n));
                for (keep, nlit) in core::iter::once((0, length)).chain(parts) {
                    if codeless[keep] != 0 {
                        continue;
                    }
                    let mut new = bits[keep];
                    if keep != 0 {
                        let k = LSYM[keep];
                        if lit[257 + k] == 0 {
                            continue;
                        }
                        new += usize::from(lit[257 + k]) + LEXTRA[k] as usize + tail;
                    }
                    if new > old && !alts.iter().any(|a| a.extra == new - old) {
                        alts.push(Alt { extra: new - old, keep: keep as u16, nlit: nlit as u16 });
                    }
                }
                if !alts.is_empty() {
                    out.push(Choice { block: bi, token: ti, dist: d, alts });
                }
            }
            p += length;
        }
    }
    out
}

/// A set of bit counts 0..=max.
#[derive(Clone)]
struct Reach(Vec<u64>);

impl Reach {
    fn has(&self, k: usize) -> bool {
        (self.0[k / 64] >> (k % 64)) & 1 != 0
    }
    /// `self |= from << by`, cut at the size of the set.
    fn or_shifted(&mut self, from: &Self, by: usize) {
        let (words, bits) = (by / 64, by % 64);
        for i in words..self.0.len() {
            let mut v = from.0[i - words] << bits;
            if bits != 0 && i > words {
                v |= from.0[i - words - 1] >> (64 - bits);
            }
            self.0[i] |= v;
        }
    }
}

pub(crate) fn stretch(buf: &[u8], mut blocks: Vec<Block>, mut slack: usize) -> Result<Vec<Block>, Error> {
    if slack == 0 {
        return Ok(blocks);
    }
    let choices = options(buf, &blocks);
    let mut chosen: Vec<Option<Alt>> = vec![None; choices.len()];
    // coarse part: whole matches, until about 3000 bits are left
    for (c, pick) in choices.iter().zip(&mut chosen) {
        if slack <= 3000 {
            break;
        }
        let mut best: Option<Alt> = None;
        for a in &c.alts {
            if a.extra + 1500 <= slack && best.is_none_or(|b| a.extra > b.extra) {
                best = Some(*a);
            }
        }
        if let Some(a) = best {
            *pick = Some(a);
            slack -= a.extra;
        }
    }
    // exact part: at most one option per remaining match
    let mut reach = Reach(vec![0; slack / 64 + 1]);
    reach.0[0] = 1;
    let mut history: Vec<(usize, Reach)> = Vec::new();
    for (k, c) in choices.iter().enumerate() {
        if chosen[k].is_some() {
            continue;
        }
        let before = reach.clone();
        for a in &c.alts {
            reach.or_shifted(&before, a.extra);
        }
        history.push((k, before));
        if reach.has(slack) {
            break;
        }
    }
    if !reach.has(slack) {
        return Err(Error::no_fit(format!("cannot use up exactly {slack} spare bits")));
    }
    let mut left = slack;
    for (k, before) in history.iter().rev() {
        if before.has(left) {
            continue;
        }
        if let Some(a) = choices[*k].alts.iter().find(|a| a.extra <= left && before.has(left - a.extra)) {
            chosen[*k] = Some(*a);
            left -= a.extra;
        }
    }
    // apply from the back so that token indices stay valid
    for (c, pick) in choices.iter().zip(&chosen).rev() {
        if let Some(a) = pick {
            let head = (a.keep != 0).then_some(Tok { len: a.keep, dist: c.dist });
            let new = head.into_iter().chain(core::iter::repeat_n(LITERAL, usize::from(a.nlit)));
            blocks[c.block].toks.splice(c.token..=c.token, new);
        }
    }
    Ok(blocks)
}
