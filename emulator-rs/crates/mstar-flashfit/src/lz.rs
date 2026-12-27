//! Match finding and the shortest-path parse, with the candidate order and tie rules of the Python code.

use std::collections::HashMap;
use std::hash::{BuildHasherDefault, Hasher};

use crate::tables::{DEXTRA, LEXTRA, LITERAL, LSYM, Tok, dsym};

const MAX_DIST: usize = 32505;
const NIL: u32 = u32::MAX;

#[derive(Default)]
struct Mix(u64);

impl Hasher for Mix {
    fn finish(&self) -> u64 {
        self.0
    }
    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.write_u32(u32::from(b));
        }
    }
    fn write_u32(&mut self, v: u32) {
        self.0 = (self.0 ^ u64::from(v)).wrapping_mul(0x9E37_79B9_7F4A_7C15).rotate_left(26);
    }
}

/// For each position of a range: `(length, shortest distance)` with increasing length.
#[derive(Default)]
pub(crate) struct Matches {
    start: Vec<u32>,
    items: Vec<Tok>,
}

impl Matches {
    pub(crate) fn at(&self, i: usize) -> &[Tok] {
        &self.items[self.start[i] as usize..self.start[i + 1] as usize]
    }

    /// The candidates of positions `from..to` with lengths cut to what fits before `to`; shorter than 3 are dropped.
    pub(crate) fn clipped(&self, from: usize, to: usize) -> Self {
        let mut out = Self { start: Vec::with_capacity(to - from + 1), items: Vec::new() };
        for i in from..to {
            out.start.push(out.items.len() as u32);
            let room = to - i;
            for &m in self.at(i) {
                let len = usize::from(m.len).min(room);
                if len >= 3 {
                    out.items.push(Tok { len: len as u16, dist: m.dist });
                }
            }
        }
        out.start.push(out.items.len() as u32);
        out
    }
}

fn common(buf: &[u8], a: usize, b: usize, limit: usize) -> usize {
    let (x, y) = (&buf[a..a + limit], &buf[b..b + limit]);
    let (xw, xr) = x.as_chunks::<8>();
    let (yw, _) = y.as_chunks::<8>();
    for (k, (p, q)) in xw.iter().zip(yw).enumerate() {
        let diff = u64::from_le_bytes(*p) ^ u64::from_le_bytes(*q);
        if diff != 0 {
            return k * 8 + (diff.trailing_zeros() / 8) as usize;
        }
    }
    let done = limit - xr.len();
    done + xr.iter().zip(&y[done..]).take_while(|(p, q)| p == q).count()
}

/// Matches of every position of `lo..hi`, looking at no more than `depth` earlier positions with the same three bytes.
pub(crate) fn matches(buf: &[u8], lo: usize, hi: usize, depth: usize) -> Matches {
    let from = lo.saturating_sub(MAX_DIST);
    let mut head: HashMap<u32, u32, BuildHasherDefault<Mix>> = HashMap::default();
    head.reserve(hi - from);
    let mut prev = vec![NIL; hi - from];
    let mut out = Matches { start: Vec::with_capacity(hi - lo + 1), items: Vec::new() };
    for p in from..hi {
        // A position without three bytes left can neither match nor be matched by a full key.
        let key = buf.get(p..p + 3).map(|k| u32::from_le_bytes([k[0], k[1], k[2], 0]));
        let slot = key.map(|k| head.entry(k).or_insert(NIL));
        if p >= lo {
            out.start.push(out.items.len() as u32);
            let limit = 258.min(hi - p);
            if let (true, Some(slot)) = (limit >= 3, slot.as_deref()) {
                let (mut q, mut best, mut steps) = (*slot, 2, 0);
                while q != NIL && steps < depth {
                    let at = q as usize;
                    if p - at > MAX_DIST {
                        break;
                    }
                    if buf[at + best] == buf[p + best] {
                        let n = common(buf, p, at, limit);
                        if n > best {
                            best = n;
                            out.items.push(Tok { len: n as u16, dist: (p - at) as u16 });
                            if n == limit {
                                break;
                            }
                        }
                    }
                    q = prev[at - from];
                    steps += 1;
                }
            }
        }
        if let Some(slot) = slot {
            prev[p - from] = *slot;
            *slot = p as u32;
        }
    }
    out.start.push(out.items.len() as u32);
    out
}

/// The longest length of each length code from 12 up.
const ENDS: [usize; 20] = [12, 14, 16, 18, 22, 26, 30, 34, 42, 50, 58, 66, 82, 98, 114, 130, 162, 194, 226, 257];

/// Cheapest tokens for `buf[lo..hi]` under the symbol costs; `cand` is indexed from `lo`.
pub(crate) fn parse(buf: &[u8], lo: usize, hi: usize, cand: &Matches, lit: &[u64], dist: &[u64]) -> Vec<Tok> {
    let n = hi - lo;
    let mut len_cost = [0u64; 259];
    for length in 3..259 {
        len_cost[length] = lit[257 + LSYM[length]] + u64::from(LEXTRA[LSYM[length]]);
    }
    let mut cost = vec![0u64; n + 1];
    let mut pick = vec![LITERAL; n];
    for i in (0..n).rev() {
        let (mut best, mut choice) = (lit[usize::from(buf[lo + i])] + cost[i + 1], LITERAL);
        let mut low = 3usize;
        for &Tok { len, dist: d } in cand.at(i) {
            let top = usize::from(len);
            let s = dsym(u32::from(d));
            let dc = dist[s] + u64::from(DEXTRA[s]);
            let mut take = |length: usize| {
                let c = len_cost[length] + dc + cost[i + length];
                if c < best {
                    (best, choice) = (c, Tok { len: length as u16, dist: d });
                }
            };
            if top != 258 {
                (low..=top.min(16)).for_each(&mut take);
                let first = ENDS.partition_point(|&e| e < low.max(17));
                let last = ENDS.partition_point(|&e| e < top);
                ENDS.get(first..last).unwrap_or_default().iter().for_each(|&e| {
                    if e >= low {
                        take(e);
                    }
                });
            }
            if top >= low {
                take(top);
            }
            low = top + 1;
        }
        (cost[i], pick[i]) = (best, choice);
    }
    let mut out = Vec::new();
    let mut i = 0;
    while i < n {
        out.push(pick[i]);
        i += usize::from(pick[i].len);
    }
    out
}
