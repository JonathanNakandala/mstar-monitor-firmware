//! Optimal parsing over a byte range against a cost model (shortest path over positions), and the cost model from statistics.

use crate::Options;
use crate::block::Freqs;
use crate::matches::Matches;
use crate::tables::{DIST_EXTRA, DIST_SYMS, LEN_EXTRA, MAX_MATCH, MIN_MATCH, Sym, dist_code, len_code};

/// Bit costs: a literal, a match length (symbol and extra bits), a distance code (symbol and extra bits).
pub(crate) struct Costs {
    lit: [f64; 256],
    len: [f64; MAX_MATCH + 1],
    dist: [f64; DIST_SYMS],
}

fn entropy(counts: &[u32]) -> Vec<f64> {
    let total: f64 = counts.iter().map(|&c| f64::from(c)).sum();
    let unused = (total.max(2.0)).log2();
    counts.iter().map(|&c| if c == 0 { unused + 1.0 } else { (total / f64::from(c)).log2() }).collect()
}

impl Costs {
    /// Costs from symbol statistics (-log2 of the frequency; symbols never seen cost about `log2(total) + 1`).
    pub(crate) fn from_freqs(f: &Freqs, opt: &Options) -> Self {
        let mut lit_counts = f.lit;
        lit_counts[256] = lit_counts[256].max(1);
        let lc = entropy(&lit_counts);
        let mut dist_counts = f.dist;
        if dist_counts.iter().all(|&c| c == 0) {
            dist_counts[0] = 1;
            dist_counts[1] = 1;
        }
        let dc = entropy(&dist_counts);
        let mut c = Self { lit: [0.0; 256], len: [0.0; MAX_MATCH + 1], dist: [0.0; DIST_SYMS] };
        c.lit.copy_from_slice(&lc[..256]);
        c.lit.iter_mut().for_each(|x| *x += opt.lit_pen);
        for l in MIN_MATCH..=MAX_MATCH {
            let code = len_code(l);
            c.len[l] =
                lc[257 + code] + f64::from(LEN_EXTRA[code]) + opt.match_pen + if l <= 4 { opt.short_pen } else { 0.0 };
        }
        for (i, d) in c.dist.iter_mut().enumerate() {
            *d = dc[i] + f64::from(DIST_EXTRA[i]);
        }
        c
    }
}

/// The cheapest symbol sequence for `data[s..e]` (matches may reach back before `s`, never past `e`).
pub(crate) fn optimal(data: &[u8], found: &Matches, from: usize, to: usize, costs: &Costs) -> Vec<Sym> {
    let n = to - from;
    let mut cost = vec![f64::INFINITY; n + 1];
    let mut step = vec![(1u16, 0u16); n + 1];
    cost[0] = 0.0;
    for i in 0..n {
        let base = cost[i];
        let lit = base + costs.lit[usize::from(data[from + i])];
        if lit < cost[i + 1] {
            cost[i + 1] = lit;
            step[i + 1] = (1, 0);
        }
        relax(found.at(from + i), i, n - i, base, costs, &mut cost, &mut step);
    }
    let mut out = Vec::new();
    let mut i = n;
    while i > 0 {
        let (len, dist) = step[i];
        out.push(if dist == 0 { Sym::lit(data[from + i - 1]) } else { Sym::mat(usize::from(len), usize::from(dist)) });
        i -= usize::from(len);
    }
    out.reverse();
    out
}

fn relax(list: &[u32], i: usize, room: usize, base: f64, costs: &Costs, cost: &mut [f64], step: &mut [(u16, u16)]) {
    let mut from = MIN_MATCH;
    for &item in list {
        let (len, dist) = ((item >> 16) as usize, (item & 0xFFFF) as usize);
        let dcost = base + costs.dist[dist_code(dist)];
        for l in from..=len.min(room) {
            let c = dcost + costs.len[l];
            if c < cost[i + l] {
                cost[i + l] = c;
                step[i + l] = (l as u16, dist as u16);
            }
        }
        from = len + 1;
    }
}
