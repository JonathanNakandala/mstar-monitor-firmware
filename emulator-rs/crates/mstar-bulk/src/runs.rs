//! Maximal byte runs of `a` found in `b`, by 64-byte seeds indexed at 32-byte steps of `b`.

#![allow(clippy::many_single_char_names)] // indices and colour channels

use std::collections::HashMap;

/// Seed length.
pub const SEED: usize = 64;
/// Step between indexed seeds.
pub const STRIDE: usize = 32;

/// A shared run.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Run {
    /// Offset in `a`.
    pub a: usize,
    /// Offset in `b`.
    pub b: usize,
    /// Length in bytes.
    pub len: usize,
}

/// Length of the common prefix of two slices (eight bytes at a time).
fn forward(a: &[u8], b: &[u8]) -> usize {
    let (wa, _) = a.as_chunks::<8>();
    let (wb, _) = b.as_chunks::<8>();
    let whole = wa.iter().zip(wb).take_while(|(x, y)| x == y).count() * 8;
    let tail = a.iter().zip(b).skip(whole);
    whole + tail.take_while(|(x, y)| x == y).count()
}

/// Length of the common suffix of two slices.
fn backward(a: &[u8], b: &[u8]) -> usize {
    let (_, wa) = a.as_rchunks::<8>();
    let (_, wb) = b.as_rchunks::<8>();
    let whole = wa.iter().rev().zip(wb.iter().rev()).take_while(|(x, y)| x == y).count() * 8;
    let tail = a.iter().rev().zip(b.iter().rev()).skip(whole);
    whole + tail.take_while(|(x, y)| x == y).count()
}

/// The runs of `a` of at least `min_run` bytes found in `b`, in order of position in `a`.
#[must_use]
pub fn shared(a: &[u8], b: &[u8], min_run: usize) -> Vec<Run> {
    let mut index: HashMap<&[u8], Vec<usize>> = HashMap::new();
    for q in (0..=b.len().saturating_sub(SEED)).step_by(STRIDE) {
        if let Some(seed) = b.get(q..q + SEED) {
            index.entry(seed).or_default().push(q);
        }
    }
    let mut runs = Vec::new();
    let (mut p, mut floor) = (0, 0);
    while let Some(seed) = a.get(p..p + SEED) {
        let Some(cands) = index.get(seed) else {
            p += 1;
            continue;
        };
        let mut best: Option<Run> = None;
        for &q in cands {
            let head = a.get(floor..p).unwrap_or_default();
            let s = backward(head, b.get(..q).unwrap_or_default());
            let e = SEED + forward(a.get(p + SEED..).unwrap_or_default(), b.get(q + SEED..).unwrap_or_default());
            let found = Run { a: p - s, b: q - s, len: s + e };
            if best.is_none_or(|x| found.len > x.len || (found.len == x.len && found.b < x.b)) {
                best = Some(found);
            }
        }
        let Some(run) = best else {
            p += 1;
            continue;
        };
        if run.len >= min_run {
            runs.push(run);
        }
        floor = run.a + run.len;
        p = if floor > p { floor } else { p + 1 };
    }
    runs
}
