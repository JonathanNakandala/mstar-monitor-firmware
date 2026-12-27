//! `image/transfer_names.py::match_shingles`: a shingle vote over the target's skeleton, verified with the score.
//!
//! Order is part of the result: candidates are Python's `Counter.most_common` (by votes, then by first vote), then
//! sorted by score, prologue agreement and diagonal; results follow the order of the functions given.

use super::{MAX_K, Skeleton, keys, score_with, sorted_keys};

/// The constants of the Python module.
#[derive(Clone, Copy, Debug)]
pub struct Params {
    /// `SHINGLE_K`.
    pub k: usize,
    /// `MIN_INSTR`.
    pub min_instr: usize,
    /// `MAX_WINDOW`.
    pub max_window: usize,
    /// `COMMON`.
    pub common: usize,
    /// `CANDIDATES`.
    pub candidates: usize,
}

/// One source function's best place in the target.
#[derive(Clone, Copy, Debug)]
pub struct Match {
    /// Index into the functions given.
    pub func: usize,
    /// First instruction in the target.
    pub d: usize,
    /// Instructions compared.
    pub w: usize,
    /// Byte offset of instruction `d` in the target.
    pub start: usize,
    /// Byte offset after the window in the target.
    pub end: usize,
    /// Unrounded score.
    pub score: f64,
    /// Votes of the diagonal.
    pub votes: u32,
    /// Score and votes of the runner-up.
    pub rival: Option<(f64, u32)>,
    /// The source function starts with the prologue.
    pub src_prologue: bool,
    /// The target place starts with the prologue.
    pub dst_prologue: bool,
}

/// `transfer_names.has_prologue`: `addi r1,r1,-N` then `sw M(r1),r9`.
#[must_use]
#[allow(clippy::verbose_bit_mask)] // the masks are the instruction bit patterns, as the Python writes them
pub fn has_prologue(data: &[u8], off: usize) -> bool {
    let d = data.get(off..).unwrap_or_default();
    let d = d.get(..8).unwrap_or(d);
    if d.len() < 6 {
        return false;
    }
    let n = match *d {
        [0x9C, b, ..] if b & 0xF3 == 0x30 => 2,
        [0x1C, 0x21, c, ..] if c & 0x83 == 0x80 => 3,
        [0xFC, 0x21, c, e, ..] if c & 0xF0 == 0xF0 && e & 3 == 0 => 4,
        _ => return false,
    };
    match d.get(n..).map(|s| s.get(..4).unwrap_or(s)) {
        Some(&[0x0D, 0x21, c, _]) => c & 0x83 == 0,
        Some(&[0xED, 0x21, c, e]) => c & 0xF0 == 0 && e & 3 == 0,
        _ => false,
    }
}

/// The target's shingles as `key << 32 | position`, sorted.
struct Index(Vec<u64>);

impl Index {
    fn new(skel: &[u8], k: usize) -> Self {
        let mut all: Vec<u64> = keys(skel, k).enumerate().map(|(p, x)| u64::from(x) << 32 | p as u64).collect();
        all.sort_unstable();
        Self(all)
    }

    /// The positions of `key`, ascending.
    fn hits(&self, key: u32) -> &[u64] {
        let from = self.0.partition_point(|&e| (e >> 32) < u64::from(key));
        let rest = self.0.get(from..).unwrap_or_default();
        let n = rest.partition_point(|&e| (e >> 32) <= u64::from(key));
        rest.get(..n).unwrap_or_default()
    }
}

/// Votes per diagonal. A slot is `position - q + w`, so diagonals before the start of the target fit.
struct Votes {
    count: Vec<u32>,
    order: Vec<usize>,
}

impl Votes {
    /// The `n` most voted slots, ties in order of first vote; leaves the counts zeroed.
    fn take_top(&mut self, n: usize) -> Vec<(usize, u32)> {
        let mut top: Vec<(usize, u32)> = Vec::new();
        for &slot in &self.order {
            let v = self.count.get_mut(slot).map_or(0, std::mem::take);
            if top.len() == n && top.last().is_none_or(|&(_, low)| v <= low) {
                continue;
            }
            let at = top.partition_point(|&(_, other)| other >= v);
            top.insert(at, (slot, v));
            top.truncate(n);
        }
        self.order.clear();
        top
    }
}

struct Candidate {
    score: f64,
    prologue: bool,
    d: usize,
    votes: u32,
}

/// `match_shingles` over `funcs` = `(offset in src, size)`.
#[must_use]
#[allow(clippy::too_many_lines)] // one pass, in the order of the Python it mirrors
pub fn match_functions(
    (src, a): (&[u8], Skeleton<'_>),
    (dst, b): (&[u8], Skeleton<'_>),
    funcs: &[(usize, usize)],
    p: Params,
) -> Vec<Match> {
    let k = p.k.clamp(1, MAX_K);
    let index = Index::new(b.skel, k);
    let mut votes = Votes { count: vec![0; b.skel.len() + p.max_window.min(a.skel.len())], order: Vec::new() };
    let (mut fp_keys, mut scratch) = (Vec::new(), Vec::new());
    let mut out = Vec::new();
    for (func, &(off, size)) in funcs.iter().enumerate() {
        let Ok(i) = a.bounds.binary_search(&off) else {
            continue;
        };
        let j = a.bounds.partition_point(|&x| x < off.saturating_add(size));
        let w = j.saturating_sub(i).min(p.max_window);
        let Some(fp) = a.skel.get(i..i + w) else {
            continue;
        };
        if w < p.min_instr {
            continue;
        }
        for (q, key) in keys(fp, k).enumerate() {
            let hits = index.hits(key);
            if hits.len() > p.common {
                continue;
            }
            for &e in hits {
                let slot = (e as u32) as usize + w - q;
                if let Some(c) = votes.count.get_mut(slot) {
                    if *c == 0 {
                        votes.order.push(slot);
                    }
                    *c += 1;
                }
            }
        }
        sorted_keys(fp, k, &mut fp_keys);
        let mut scored: Vec<Candidate> = Vec::new();
        for (slot, v) in votes.take_top(p.candidates) {
            let Some(d) = slot.checked_sub(w) else {
                continue;
            };
            let (Some(window), Some(&at)) = (b.skel.get(d..d + w), b.bounds.get(d)) else {
                continue;
            };
            if v < 2 {
                continue;
            }
            scored.push(Candidate {
                score: score_with(fp, &fp_keys, window, k, &mut scratch),
                prologue: has_prologue(dst, at),
                d,
                votes: v,
            });
        }
        let src_prologue = has_prologue(src, off);
        let misses = |c: &Candidate| src_prologue && !c.prologue;
        scored.sort_by(|x, y| {
            y.score.total_cmp(&x.score).then_with(|| misses(x).cmp(&misses(y))).then_with(|| x.d.cmp(&y.d))
        });
        let Some(best) = scored.first() else {
            continue;
        };
        let rival = scored.iter().skip(1).find(|c| c.d.abs_diff(best.d) > 4);
        out.push(Match {
            func,
            d: best.d,
            w,
            start: b.bounds.get(best.d).copied().unwrap_or(dst.len()),
            end: b.bounds.get(best.d + w).copied().unwrap_or(dst.len()),
            score: best.score,
            votes: best.votes,
            rival: rival.map(|c| (c.score, c.votes)),
            src_prologue,
            dst_prologue: best.prologue,
        });
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn top_keeps_first_vote_order_between_equal_counts() {
        let mut votes = Votes { count: vec![2, 3, 2, 3, 1], order: vec![2, 3, 0, 4, 1] };
        assert_eq!(votes.take_top(3), [(3, 3), (1, 3), (2, 2)]);
        assert!(votes.count.iter().all(|&c| c == 0));
    }

    #[test]
    fn prologue_needs_both_instructions() {
        assert!(has_prologue(&[0x9C, 0x30, 0x0D, 0x21, 0x00, 0x00], 0));
        assert!(!has_prologue(&[0x9C, 0x30, 0x0D, 0x22, 0x00, 0x00], 0));
        assert!(!has_prologue(&[0x9C, 0x30, 0x0D, 0x21, 0x00], 0));
    }
}
