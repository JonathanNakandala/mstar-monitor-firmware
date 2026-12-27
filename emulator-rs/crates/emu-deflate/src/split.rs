//! Block splitting: start from small chunks of symbols and merge neighbours while merging saves bits (exact block sizes).

use crate::block::{Freqs, plan};
use crate::tables::Sym;
use std::collections::BinaryHeap;

struct Node {
    freq: Freqs,
    start: usize,
    end: usize,
    bits: i64,
    prev: usize,
    next: usize,
    alive: bool,
    ver: u32,
}

fn cost(f: &Freqs, pen: i64) -> i64 {
    plan(f).bits as i64 + pen
}

fn chunks(syms: &[Sym], chunk: usize, pen: i64) -> Vec<Node> {
    let count = syms.len().div_ceil(chunk).max(1);
    (0..count)
        .map(|k| {
            let (start, end) = (k * chunk, ((k + 1) * chunk).min(syms.len()));
            let freq = Freqs::of(&syms[start..end]);
            let bits = cost(&freq, pen);
            Node { freq, start, end, bits, prev: k.wrapping_sub(1), next: k + 1, alive: true, ver: 0 }
        })
        .collect()
}

/// Entry: (saving, Reverse(left), left version, right version).
type Entry = (i64, std::cmp::Reverse<usize>, u32, u32);

fn offer(nodes: &[Node], l: usize, max_syms: usize, pen: i64, heap: &mut BinaryHeap<Entry>) {
    let Some(r) = nodes.get(l).map(|n| n.next).filter(|&r| r < nodes.len() && nodes[r].alive) else { return };
    if nodes[r].end - nodes[l].start > max_syms {
        return;
    }
    let mut f = nodes[l].freq.clone();
    f.add(&nodes[r].freq);
    let saving = nodes[l].bits + nodes[r].bits - cost(&f, pen);
    if saving >= 0 {
        heap.push((saving, std::cmp::Reverse(l), nodes[l].ver, nodes[r].ver));
    }
}

/// Block boundaries as symbol ranges `[start, end)` covering all of `syms`; no block over `max_syms` symbols.
pub(crate) fn split(
    syms: &[Sym],
    chunk: usize,
    max_syms: usize,
    block_pen: f64,
    min_syms: usize,
    dp: bool,
) -> Vec<(usize, usize)> {
    if dp && let Some(b) = split_dp(syms, chunk, max_syms, block_pen as i64, min_syms) {
        return b;
    }
    split_greedy(syms, chunk, max_syms, block_pen, min_syms)
}

/// The partition of the chunks into blocks (each `min_syms..=max_syms` symbols) with the least total cost, by dynamic programming.
fn split_dp(syms: &[Sym], chunk: usize, max_syms: usize, pen: i64, min_syms: usize) -> Option<Vec<(usize, usize)>> {
    let nodes = chunks(syms, chunk, pen);
    let m = nodes.len();
    let mut best = vec![i64::MAX; m + 1];
    let mut from = vec![0usize; m + 1];
    best[0] = 0;
    for j in 0..m {
        if best[j] == i64::MAX {
            continue;
        }
        let mut f = Freqs::new();
        for i in j + 1..=m {
            let size = nodes[i - 1].end - nodes[j].start;
            if size > max_syms && i > j + 1 {
                break;
            }
            f.add(&nodes[i - 1].freq);
            if size < min_syms && !(j == 0 && i == m) {
                continue;
            }
            let c = best[j] + cost(&f, pen);
            if c < best[i] {
                (best[i], from[i]) = (c, j);
            }
        }
    }
    if best[m] == i64::MAX {
        return None;
    }
    let (mut out, mut i) = (Vec::new(), m);
    while i > 0 {
        out.push((nodes[from[i]].start, nodes[i - 1].end));
        i = from[i];
    }
    out.reverse();
    Some(out)
}

fn split_greedy(syms: &[Sym], chunk: usize, max_syms: usize, block_pen: f64, min_syms: usize) -> Vec<(usize, usize)> {
    let pen = block_pen as i64;
    let mut nodes = chunks(syms, chunk, pen);
    let mut heap = BinaryHeap::new();
    for l in 0..nodes.len() {
        offer(&nodes, l, max_syms, pen, &mut heap);
    }
    while let Some((_, std::cmp::Reverse(l), vl, vr)) = heap.pop() {
        let r = nodes[l].next;
        if !nodes[l].alive || nodes[l].ver != vl || r >= nodes.len() || !nodes[r].alive || nodes[r].ver != vr {
            continue;
        }
        let rf = nodes[r].freq.clone();
        nodes[l].freq.add(&rf);
        nodes[l].end = nodes[r].end;
        nodes[l].bits = cost(&nodes[l].freq, pen);
        nodes[l].ver += 1;
        nodes[r].alive = false;
        let after = nodes[r].next;
        nodes[l].next = after;
        if after < nodes.len() {
            nodes[after].prev = l;
        }
        offer(&nodes, l, max_syms, pen, &mut heap);
        let p = nodes[l].prev;
        if p < nodes.len() {
            offer(&nodes, p, max_syms, pen, &mut heap);
        }
    }
    let mut out: Vec<(usize, usize)> = nodes.iter().filter(|n| n.alive).map(|n| (n.start, n.end)).collect();
    enforce_min(&mut out, min_syms, max_syms);
    out
}

/// Merge every block under `min_syms` symbols into its smaller neighbour (when the result stays within `max_syms`).
fn enforce_min(blocks: &mut Vec<(usize, usize)>, min_syms: usize, max_syms: usize) {
    while blocks.len() > 1 {
        let size = |k: usize| blocks[k].1 - blocks[k].0;
        let Some(k) = (0..blocks.len()).filter(|&k| size(k) < min_syms).min_by_key(|&k| size(k)) else { return };
        let left = k.checked_sub(1).filter(|&l| size(l) + size(k) <= max_syms);
        let right = (k + 1 < blocks.len()).then_some(k + 1).filter(|&r| size(r) + size(k) <= max_syms);
        let other = match (left, right) {
            (Some(l), Some(r)) => {
                if size(l) <= size(r) {
                    l
                } else {
                    r
                }
            }
            (Some(x), None) | (None, Some(x)) => x,
            (None, None) => return,
        };
        let (lo, hi) = (k.min(other), k.max(other));
        blocks[lo].1 = blocks[hi].1;
        blocks.remove(hi);
    }
}
