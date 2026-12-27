//! Opcode-skeleton shingle matching: `score` and `locate` of `mstarfw/image/shingle.py`; [`names`] has
//! `match_shingles` of `image/transfer_names.py`.
//!
//! A shingle is `k` consecutive skeleton bytes (`1..=4`), packed into a `u32`, so equal keys mean equal bytes.
//! The Jaccard overlap of two shingle multisets is `shared / (n_a + n_b - shared)`.
//! Callers give the skeleton (instruction boundaries and masked first bytes); no decoding happens here.

pub mod names;

/// A buffer's instruction boundaries and, per instruction, its masked first byte.
#[derive(Clone, Copy, Debug)]
pub struct Skeleton<'a> {
    /// Byte offset of every instruction, ascending.
    pub bounds: &'a [usize],
    /// One byte per entry of `bounds`.
    pub skel: &'a [u8],
}

/// The largest shingle length a key holds.
pub const MAX_K: usize = 4;

fn key(shingle: &[u8]) -> u32 {
    shingle.iter().fold(0, |k, &b| k << 8 | u32::from(b))
}

/// The keys of every shingle of `s`, in order. `k` is clamped to `1..=MAX_K`.
fn keys(s: &[u8], k: usize) -> impl Iterator<Item = u32> + '_ {
    s.windows(k.clamp(1, MAX_K)).map(key)
}

fn sorted_keys(s: &[u8], k: usize, out: &mut Vec<u32>) {
    out.clear();
    out.extend(keys(s, k));
    out.sort_unstable();
}

/// Size of the multiset intersection of two sorted key lists.
fn shared(a: &[u32], b: &[u32]) -> usize {
    let (mut i, mut j, mut n) = (0, 0, 0);
    while let (Some(x), Some(y)) = (a.get(i), b.get(j)) {
        n += usize::from(x == y);
        i += usize::from(x <= y);
        j += usize::from(y <= x);
    }
    n
}

fn jaccard(shared: usize, total: usize) -> f64 {
    let union = total - shared;
    if union == 0 { 0.0 } else { shared as f64 / union as f64 }
}

/// `shingle.score` with the first window's sorted keys given; `scratch` holds the second window's.
fn score_with(a: &[u8], a_keys: &[u32], b: &[u8], k: usize, scratch: &mut Vec<u32>) -> f64 {
    if a == b {
        return 1.0;
    }
    if a.len() < k || b.len() < k {
        return 0.0;
    }
    sorted_keys(b, k, scratch);
    jaccard(shared(a_keys, scratch), a_keys.len() + scratch.len())
}

/// `shingle.score`.
#[must_use]
pub fn score(a: &[u8], b: &[u8], k: usize) -> f64 {
    let mut a_keys = Vec::new();
    sorted_keys(a, k, &mut a_keys);
    score_with(a, &a_keys, b, k, &mut Vec::new())
}

/// The shingle counts of a window sliding over a buffer, against a fixed fingerprint.
struct Sliding {
    /// Distinct fingerprint keys, sorted, and how often the fingerprint has each.
    keys: Vec<u32>,
    want: Vec<u32>,
    have: Vec<u32>,
    shared: usize,
}

impl Sliding {
    fn new(fp: &[u8], k: usize) -> Self {
        let mut all = Vec::new();
        sorted_keys(fp, k, &mut all);
        let (mut distinct, mut want) = (Vec::new(), Vec::new());
        for run in all.chunk_by(|a, b| a == b) {
            distinct.extend(run.first());
            want.push(run.len() as u32);
        }
        let have = vec![0; distinct.len()];
        Self { keys: distinct, want, have, shared: 0 }
    }

    fn add(&mut self, slot: usize) {
        if let (Some(h), Some(&w)) = (self.have.get_mut(slot), self.want.get(slot)) {
            self.shared += usize::from(*h < w);
            *h += 1;
        }
    }

    fn remove(&mut self, slot: usize) {
        if let (Some(h), Some(&w)) = (self.have.get_mut(slot), self.want.get(slot)) {
            *h -= 1;
            self.shared -= usize::from(*h < w);
        }
    }
}

/// `shingle.locate` on a skeleton already walked: `(offset, score)`, best first, ties nearest to `near` and then
/// lowest offset, at most `top` of them. The window slides, so the cost does not grow with the fingerprint.
#[must_use]
pub fn locate(
    target: Skeleton<'_>,
    fp: &[u8],
    near: Option<i64>,
    radius: Option<i64>,
    k: usize,
    top: usize,
) -> Vec<(usize, f64)> {
    let (w, k) = (fp.len(), k.clamp(1, MAX_K));
    let Some(&first) = fp.first() else {
        return Vec::new();
    };
    if target.skel.len() < w {
        return Vec::new();
    }
    let mut window = Sliding::new(fp, k);
    let per_window = (w + 1).saturating_sub(k);
    // For each shingle position of the target, the fingerprint key it is (or one past the end for none).
    let slots: Vec<usize> = if per_window == 0 {
        Vec::new()
    } else {
        let none = window.keys.len();
        keys(target.skel, k).map(|x| window.keys.binary_search(&x).unwrap_or(none)).collect()
    };
    for &s in slots.iter().take(per_window) {
        window.add(s);
    }
    let mut out: Vec<(usize, f64)> = Vec::new();
    for (i, (win, &off)) in target.skel.windows(w).zip(target.bounds).enumerate() {
        if i > 0
            && per_window > 0
            && let (Some(&gone), Some(&new)) = (slots.get(i - 1), slots.get(i - 1 + per_window))
        {
            window.remove(gone);
            window.add(new);
        }
        if win.first() != Some(&first) {
            continue;
        }
        if let (Some(n), Some(r)) = (near, radius) {
            let at = off as i64;
            if at < n.saturating_sub(r) || at > n.saturating_add(r) {
                continue;
            }
        }
        let score = if win == fp {
            1.0
        } else if per_window == 0 {
            0.0
        } else {
            jaccard(window.shared, 2 * per_window)
        };
        out.push((off, score));
    }
    let distance = |off: usize| near.map_or(0, |n| (off as i64).saturating_sub(n).unsigned_abs());
    out.sort_by(|a, b| b.1.total_cmp(&a.1).then_with(|| distance(a.0).cmp(&distance(b.0))));
    out.truncate(top);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn score_is_jaccard_of_shingles() {
        assert!((score(b"abcde", b"abcde", 4) - 1.0).abs() < f64::EPSILON);
        // abcd shared; bcde and bcdf are not.
        assert!((score(b"abcde", b"abcdf", 4) - 1.0 / 3.0).abs() < f64::EPSILON);
        assert!(score(b"ab", b"cd", 4).abs() < f64::EPSILON);
    }

    #[test]
    fn sliding_locate_agrees_with_score() {
        let skel: Vec<u8> = (0..600u32).map(|i| (i * i % 7 * 4) as u8).collect();
        let bounds: Vec<usize> = (0..skel.len()).collect();
        let target = Skeleton { bounds: &bounds, skel: &skel };
        for (at, w) in [(3, 1), (10, 3), (50, 4), (100, 49)] {
            let fp = skel.get(at..at + w).unwrap_or_default();
            let got = locate(target, fp, Some(at as i64), None, 4, usize::MAX);
            assert!(!got.is_empty());
            for (off, s) in got {
                let other = skel.get(off..off + w).unwrap_or_default();
                assert!((s - score(fp, other, 4)).abs() < f64::EPSILON, "{off} {w}");
            }
        }
    }
}
