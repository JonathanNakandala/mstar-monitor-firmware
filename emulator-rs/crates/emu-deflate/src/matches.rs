//! Hash-chain match finder: for every position the Pareto list of (length, distance) matches (each longer than all nearer ones).

use crate::tables::{MAX_MATCH, MIN_MATCH};

const NIL: u32 = u32::MAX;
const HASH_BITS: u32 = 16;

/// Candidate matches per position, packed `length << 16 | distance`, lengths strictly increasing along a position's list.
pub(crate) struct Matches {
    start: Vec<u32>,
    items: Vec<u32>,
}

impl Matches {
    pub(crate) fn at(&self, pos: usize) -> &[u32] {
        &self.items[self.start[pos] as usize..self.start[pos + 1] as usize]
    }
}

fn hash(data: &[u8], i: usize) -> usize {
    let v = u32::from(data[i]) | u32::from(data[i + 1]) << 8 | u32::from(data[i + 2]) << 16;
    (v.wrapping_mul(0x9E37_79B1) >> (32 - HASH_BITS)) as usize
}

fn match_len(data: &[u8], a: usize, b: usize, limit: usize) -> usize {
    let mut n = 0;
    while n < limit && data[a + n] == data[b + n] {
        n += 1;
    }
    n
}

/// Find the matches of every position: chains of at most `max_chain` candidates, distances up to `max_dist`.
pub(crate) fn find(data: &[u8], max_chain: usize, max_dist: usize) -> Matches {
    let total = data.len();
    let mut head = vec![NIL; 1 << HASH_BITS];
    let mut prev = vec![NIL; total];
    let mut start = Vec::with_capacity(total + 1);
    let mut items = Vec::new();
    for i in 0..total {
        start.push(items.len() as u32);
        if i + MIN_MATCH > total {
            continue;
        }
        let limit = MAX_MATCH.min(total - i);
        let slot = hash(data, i);
        let (mut cand, mut best, mut steps) = (head[slot], MIN_MATCH - 1, 0);
        while cand != NIL && steps < max_chain && best < limit {
            let at = cand as usize;
            if i - at > max_dist {
                break;
            }
            if data[at + best] == data[i + best] {
                let found = match_len(data, at, i, limit);
                if found > best {
                    best = found;
                    items.push((found as u32) << 16 | (i - at) as u32);
                }
            }
            cand = prev[at];
            steps += 1;
        }
        prev[i] = head[slot];
        head[slot] = i as u32;
    }
    start.push(items.len() as u32);
    Matches { start, items }
}
