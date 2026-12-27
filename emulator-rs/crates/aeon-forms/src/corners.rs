//! Operand corner words of one form: each field alone at its edge values with the others at a typical value, equal
//! registers, all fields zero / maximal, plus the two decode-only probes (ignored bits set, reserved bits set).

use crate::pattern::Pattern;

/// What a generated word is for.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Purpose {
    /// A canonical encoding: assembling its text must give the same bytes.
    Canonical,
    /// The typical word with every decoder-ignored bit set: must decode as the typical word does.
    IgnoredBits,
    /// The typical word with every reserved (`-`) bit set: must not decode as this form.
    ReservedBits,
}

/// One generated word.
#[derive(Clone, Debug)]
pub struct Corner {
    /// Why it exists, e.g. `typical`, `A=31`, `eqreg=3`.
    pub kind: String,
    /// What the word is checked for.
    pub purpose: Purpose,
    /// The instruction word.
    pub word: u32,
}

fn typical(p: &Pattern) -> u32 {
    (0..p.fields.len()).fold(p.base, |w, i| p.put(w, i, 5.min(max(p.width(i)))))
}

fn max(width: usize) -> u32 {
    if width >= 32 { u32::MAX } else { (1u32 << width) - 1 }
}

/// The edge values of a field of `width` bits, ascending and without repeats.
#[must_use]
pub fn edge_values(width: usize) -> Vec<u32> {
    let top = max(width);
    let sign = if width == 0 { 0 } else { 1u32 << (width - 1) };
    let mut v = vec![0, 1, top.saturating_sub(1), top, sign, sign.saturating_sub(1)];
    if width == 5 {
        v.push(9);
    }
    v.retain(|x| *x <= top);
    v.sort_unstable();
    v.dedup();
    v
}

/// Every corner word of `p`, without repeats (the first purpose for a word wins).
#[must_use]
pub fn corners(p: &Pattern) -> Vec<Corner> {
    let base = typical(p);
    let mut out = vec![Corner { kind: "typical".into(), purpose: Purpose::Canonical, word: base }];
    for (i, (name, _)) in p.fields.iter().enumerate() {
        for v in edge_values(p.width(i)) {
            out.push(Corner { kind: format!("{name}={v}"), purpose: Purpose::Canonical, word: p.put(base, i, v) });
        }
    }
    let all = |f: &dyn Fn(usize) -> u32| (0..p.fields.len()).fold(p.base, |w, i| p.put(w, i, f(p.width(i))));
    out.push(Corner { kind: "all-zero".into(), purpose: Purpose::Canonical, word: all(&|_| 0) });
    out.push(Corner { kind: "all-max".into(), purpose: Purpose::Canonical, word: all(&max) });
    for r in [0u32, 1, 3, 31] {
        let word = (0..p.fields.len()).fold(base, |w, i| if p.width(i) == 5 { p.put(w, i, r) } else { w });
        out.push(Corner { kind: format!("eqreg={r}"), purpose: Purpose::Canonical, word });
    }
    if p.ignored != 0 {
        out.push(Corner { kind: "ignored=1".into(), purpose: Purpose::IgnoredBits, word: base | p.ignored });
    }
    if p.reserved != 0 {
        out.push(Corner { kind: "reserved=1".into(), purpose: Purpose::ReservedBits, word: base | p.reserved });
    }
    let mut seen = std::collections::HashSet::new();
    out.retain(|c| seen.insert((c.word, c.purpose == Purpose::Canonical)));
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn edges_of_a_five_bit_register_field() {
        assert_eq!(edge_values(5), vec![0, 1, 9, 15, 16, 30, 31]);
        assert_eq!(edge_values(1), vec![0, 1]);
    }

    #[test]
    fn corners_are_distinct_and_keep_fixed_bits() {
        let p = Pattern::parse("bn.t", "000000DDDDDAAAAA----11.1").unwrap_or_else(|| unreachable!());
        let c = corners(&p);
        let words: std::collections::HashSet<u32> = c.iter().map(|x| x.word).collect();
        assert_eq!(words.len(), c.len());
        let canon = c.iter().filter(|x| x.purpose == Purpose::Canonical);
        assert!(canon.into_iter().all(|x| x.word & (p.reserved | p.ignored) == 0 && x.word & p.base == p.base));
        assert!(c.iter().any(|x| x.purpose == Purpose::ReservedBits));
        assert!(c.iter().any(|x| x.purpose == Purpose::IgnoredBits));
    }
}
