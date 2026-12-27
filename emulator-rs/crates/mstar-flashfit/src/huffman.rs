//! Length-limited Huffman code lengths by package-merge with the exact tie rules of the Python code (which differ from
//! `emu-deflate`'s): items and packages are ordered by (weight, symbol list), and equal pairs take the item first.

pub(crate) use emu_deflate::canonical_codes as codes;

/// A (weight, symbol list) pair; the list is a range of the arena.
#[derive(Clone, Copy)]
struct Pack {
    weight: u64,
    start: u32,
    len: u32,
}

fn syms(arena: &[u16], p: Pack) -> &[u16] {
    &arena[p.start as usize..(p.start + p.len) as usize]
}

fn less(arena: &[u16], a: Pack, b: Pack) -> bool {
    a.weight < b.weight || (a.weight == b.weight && syms(arena, a) < syms(arena, b))
}

/// Code lengths (0 for unused symbols); at least two symbols get a code.
pub(crate) fn limited_lengths(freq: &[u32], limit: usize) -> Vec<u8> {
    let mut used: Vec<u16> = (0..freq.len()).filter(|&s| freq[s] != 0).map(|s| s as u16).collect();
    for s in 0..freq.len() as u16 {
        if used.len() >= 2 {
            break;
        }
        if !used.contains(&s) {
            used.push(s);
        }
    }
    let mut arena: Vec<u16> = Vec::with_capacity(used.len() * limit * limit);
    let mut items: Vec<Pack> = Vec::with_capacity(used.len());
    for &s in &used {
        items.push(Pack { weight: u64::from(freq[usize::from(s)].max(1)), start: arena.len() as u32, len: 1 });
        arena.push(s);
    }
    items.sort_by(|a, b| (a.weight, syms(&arena, *a)).cmp(&(b.weight, syms(&arena, *b))));
    let (mut packs, mut merged): (Vec<Pack>, Vec<Pack>) = (Vec::new(), Vec::new());
    for level in 0..limit {
        merge(&arena, &items, &packs, &mut merged);
        if level + 1 < limit {
            packs.clear();
            for &[a, b] in merged.as_chunks::<2>().0 {
                let start = arena.len() as u32;
                arena.extend_from_within(a.start as usize..(a.start + a.len) as usize);
                arena.extend_from_within(b.start as usize..(b.start + b.len) as usize);
                packs.push(Pack { weight: a.weight + b.weight, start, len: a.len + b.len });
            }
        }
    }
    let mut out = vec![0u8; freq.len()];
    for &p in merged.iter().take(2 * used.len() - 2) {
        for &s in syms(&arena, p) {
            out[usize::from(s)] += 1;
        }
    }
    out
}

fn merge(arena: &[u16], a: &[Pack], b: &[Pack], out: &mut Vec<Pack>) {
    out.clear();
    let (mut i, mut j) = (0, 0);
    while i < a.len() && j < b.len() {
        if less(arena, b[j], a[i]) {
            out.push(b[j]);
            j += 1;
        } else {
            out.push(a[i]);
            i += 1;
        }
    }
    out.extend_from_slice(&a[i..]);
    out.extend_from_slice(&b[j..]);
}
