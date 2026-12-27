//! The dynamic block header: code-length run coding (codes 16, 17, 18) tuned by trying every combination, and its own tree.

use crate::huffman;
use crate::tables::CL_ORDER;

/// One code-length item: the code-length symbol (0..=18), its extra bits and their value.
#[derive(Clone, Copy)]
pub(crate) struct Item {
    pub(crate) sym: u8,
    pub(crate) extra_bits: u8,
    pub(crate) extra: u8,
}

/// The coded header after HLIT, HDIST: items for the literal then the distance lengths, and the code-length tree.
pub(crate) struct Header {
    pub(crate) items: Vec<Item>,
    pub(crate) cl_len: Vec<u8>,
    pub(crate) hclen: usize,
    pub(crate) bits: u64,
}

fn push(out: &mut Vec<Item>, sym: u8, extra_bits: u8, extra: usize) {
    out.push(Item { sym, extra_bits, extra: extra as u8 });
}

/// Run coding of one length list (a run never crosses from the literal list into the distance list).
fn rle(lens: &[u8], flags: u8, out: &mut Vec<Item>) {
    let (use16, use17, use18) = (flags & 1 != 0, flags & 2 != 0, flags & 4 != 0);
    let mut i = 0;
    while i < lens.len() {
        let v = lens[i];
        let mut run = lens[i..].iter().take_while(|&&x| x == v).count();
        i += run;
        if v == 0 {
            while run > 0 {
                let n = if use18 && run >= 11 {
                    let n = run.min(138);
                    push(out, 18, 7, n - 11);
                    n
                } else if use17 && run >= 3 {
                    let n = run.min(10);
                    push(out, 17, 3, n - 3);
                    n
                } else {
                    push(out, 0, 0, 0);
                    1
                };
                run -= n;
            }
        } else {
            push(out, v, 0, 0);
            run -= 1;
            while use16 && run >= 3 {
                let n = run.min(6);
                push(out, 16, 2, n - 3);
                run -= n;
            }
            for _ in 0..run {
                push(out, v, 0, 0);
            }
        }
    }
}

/// The cheapest header for these (already trimmed) length lists over the eight run-coding combinations.
pub(crate) fn best(lit: &[u8], dist: &[u8]) -> Header {
    (0..8u8).map(|flags| build(lit, dist, flags)).min_by_key(|h| h.bits).unwrap_or_else(|| build(lit, dist, 0))
}

fn build(lit: &[u8], dist: &[u8], flags: u8) -> Header {
    let mut items = Vec::new();
    rle(lit, flags, &mut items);
    rle(dist, flags, &mut items);
    let mut freq = [0u32; 19];
    for it in &items {
        freq[usize::from(it.sym)] += 1;
    }
    let mut adj = freq;
    pad_to_two(&mut adj);
    let cl_len = huffman::lengths(&adj, 7);
    let hclen = CL_ORDER.iter().rposition(|&s| cl_len[s] > 0).map_or(4, |p| (p + 1).max(4));
    let mut bits = 14 + 3 * hclen as u64;
    for it in &items {
        bits += u64::from(cl_len[usize::from(it.sym)]) + u64::from(it.extra_bits);
    }
    Header { items, cl_len, hclen, bits }
}

/// A prefix code needs two used symbols to be complete: give unused ones a count until there are two.
pub(crate) fn pad_to_two(counts: &mut [u32]) {
    let mut used = counts.iter().filter(|&&f| f > 0).count();
    for c in counts.iter_mut() {
        if used >= 2 {
            break;
        }
        if *c == 0 {
            *c = 1;
            used += 1;
        }
    }
}
