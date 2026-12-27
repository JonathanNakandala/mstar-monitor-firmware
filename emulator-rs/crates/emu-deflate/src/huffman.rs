//! Length-limited Huffman code lengths by package-merge (optimal for the limit), and canonical codes.

/// Code lengths (0 for unused symbols) of an optimal prefix code with no length over `limit`.
/// With one used symbol the length is 1. `limit` must allow `used <= 2^limit`.
pub(crate) fn lengths(freq: &[u32], limit: usize) -> Vec<u8> {
    let mut leaves: Vec<usize> = (0..freq.len()).filter(|&i| freq[i] > 0).collect();
    leaves.sort_by_key(|&i| (freq[i], i));
    let n = leaves.len();
    let mut out = vec![0u8; freq.len()];
    if n == 0 {
        return out;
    }
    if n == 1 {
        out[leaves[0]] = 1;
        return out;
    }
    let weights: Vec<u64> = leaves.iter().map(|&i| u64::from(freq[i])).collect();
    let levels = build_levels(&weights, limit);
    let mut need = 2 * n - 2;
    for level in &levels {
        let packages = level[..need.min(level.len())].iter().filter(|&&(_, p)| p).count();
        let taken_leaves = need.min(level.len()) - packages;
        for &leaf in &leaves[..taken_leaves] {
            out[leaf] += 1;
        }
        need = 2 * packages;
    }
    out
}

/// Package-merge lists from level 1 (index 0) down to `limit`; items are `(weight, is_package)` sorted by weight.
fn build_levels(weights: &[u64], limit: usize) -> Vec<Vec<(u64, bool)>> {
    let leaf_items: Vec<(u64, bool)> = weights.iter().map(|&w| (w, false)).collect();
    let mut levels = vec![leaf_items.clone()];
    for _ in 1..limit {
        let prev = levels.last().map_or(&leaf_items, |l| l);
        let packages: Vec<(u64, bool)> = prev.as_chunks::<2>().0.iter().map(|[a, b]| (a.0 + b.0, true)).collect();
        levels.push(merge(&leaf_items, &packages));
    }
    levels.reverse();
    levels
}

fn merge(leaves: &[(u64, bool)], packages: &[(u64, bool)]) -> Vec<(u64, bool)> {
    let mut out = Vec::with_capacity(leaves.len() + packages.len());
    let (mut i, mut j) = (0, 0);
    while i < leaves.len() || j < packages.len() {
        if j >= packages.len() || (i < leaves.len() && leaves[i].0 <= packages[j].0) {
            out.push(leaves[i]);
            i += 1;
        } else {
            out.push(packages[j]);
            j += 1;
        }
    }
    out
}

/// Canonical codes for `lengths`, bit-reversed so they can be written least significant bit first.
#[must_use]
pub fn codes(lengths: &[u8]) -> Vec<u16> {
    let mut count = [0u32; 16];
    for &l in lengths {
        count[usize::from(l)] += 1;
    }
    count[0] = 0;
    let mut next = [0u32; 16];
    let mut code = 0u32;
    for bits in 1..16 {
        code = (code + count[bits - 1]) << 1;
        next[bits] = code;
    }
    lengths
        .iter()
        .map(|&l| {
            if l == 0 {
                return 0;
            }
            let c = next[usize::from(l)];
            next[usize::from(l)] += 1;
            (c as u16).reverse_bits() >> (16 - u32::from(l))
        })
        .collect()
}
