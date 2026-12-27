//! The n-gram index of an id stream, with `Listing.ngram_index(cap)` semantics.

use std::collections::HashMap;

/// Buckets of positions per n-gram, as flat arrays: bucket `b` is the n-gram `grams[b*n..(b+1)*n]` found at
/// `positions[offsets[b]..offsets[b+1]]` (ascending). Buckets are in order of first appearance.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct NgramIndex {
    /// The n-gram length.
    pub n: usize,
    /// `n` ids per bucket.
    pub grams: Vec<u32>,
    /// `buckets + 1` offsets into `positions`.
    pub offsets: Vec<u32>,
    /// Start positions of all kept occurrences.
    pub positions: Vec<u32>,
}

/// Index every window of `n` ids; a window that occurs more than `cap` times is dropped entirely (Python appends
/// while the list holds at most `cap` entries and filters lists longer than `cap` afterwards: the kept lists are
/// exactly the windows with at most `cap` occurrences, each with all of them, in order).
#[must_use]
pub fn ngram_index(ids: &[u32], n: usize, cap: usize) -> NgramIndex {
    let mut out = NgramIndex { n, offsets: vec![0], ..NgramIndex::default() };
    if n == 0 || ids.len() < n {
        return out;
    }
    let mut bucket_of: Vec<u32> = Vec::with_capacity(ids.len() - n + 1);
    let mut seen: HashMap<&[u32], u32> = HashMap::new();
    let mut firsts: Vec<usize> = Vec::new();
    let mut counts: Vec<u32> = Vec::new();
    for (i, w) in ids.windows(n).enumerate() {
        let b = *seen.entry(w).or_insert_with(|| {
            firsts.push(i);
            counts.push(0);
            (counts.len() - 1) as u32
        });
        if let Some(c) = counts.get_mut(b as usize) {
            *c += 1;
        }
        bucket_of.push(b);
    }
    let mut slot: Vec<Option<u32>> = vec![None; counts.len()]; // kept bucket number, in first-appearance order
    let mut kept = 0u32;
    let mut total = 0u32;
    for (b, &c) in counts.iter().enumerate() {
        if c as usize <= cap
            && let (Some(s), Some(&first)) = (slot.get_mut(b), firsts.get(b))
        {
            *s = Some(kept);
            kept += 1;
            total += c;
            out.offsets.push(total);
            out.grams.extend(ids.iter().skip(first).take(n));
        }
    }
    let mut cursor: Vec<u32> = out.offsets.clone();
    out.positions = vec![0; total as usize];
    for (i, &b) in bucket_of.iter().enumerate() {
        let Some(Some(k)) = slot.get(b as usize) else { continue };
        if let Some(c) = cursor.get_mut(*k as usize)
            && let Some(p) = out.positions.get_mut(*c as usize)
        {
            *p = i as u32;
            *c += 1;
        }
    }
    out
}
