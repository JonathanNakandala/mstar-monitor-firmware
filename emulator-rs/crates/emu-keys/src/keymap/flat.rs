//! Flat UI-state model probe: what the KTC, GP27U and Dough applications have instead of a window list. A UI state
//! byte indexes a word table whose entries are zero or the address of a per-language string table (records of pointer,
//! length, padding). This module finds those tables by data and the code that indexes them; it decodes no strings.

use super::anchors::Anchors;
use super::image::AppImage;
use std::collections::BTreeSet;

/// A run of language records: `(pointer, length u16, pad u16 = 0)`, each pointer the previous one plus its length.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct StrTable {
    /// Address of the first record.
    pub base: u32,
    /// Number of records (the languages).
    pub records: usize,
}

/// A word table indexed by the UI state whose entries are zero or the address of a [`StrTable`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct StrPageTable {
    /// Address of the first non-zero entry.
    pub first: u32,
    /// Entries from the first to the last non-zero one.
    pub entries: usize,
    /// Non-zero entries.
    pub non_zero: usize,
    /// Distinct string tables named.
    pub distinct: usize,
}

const MIN_RECORDS: usize = 4;
const MIN_PAGE_ENTRIES: usize = 8;

fn record(img: &AppImage<'_>, addr: u32) -> Option<(u32, u16)> {
    let (p, len, pad) = (img.u32(addr)?, img.u16(addr + 4)?, img.u16(addr + 6)?);
    (img.contains(p) && (1..0x4000).contains(&len) && pad == 0).then_some((p, len))
}

/// The maximal runs of chained language records (at least four), found by data scan.
#[must_use]
pub fn string_tables(img: &AppImage<'_>) -> Vec<StrTable> {
    let mut out: Vec<StrTable> = Vec::new();
    let mut addr = img.base().next_multiple_of(4);
    while addr.saturating_add(8) <= img.end() {
        let mut n = 0usize;
        let mut prev: Option<(u32, u16)> = None;
        while let Some((p, l)) = record(img, addr + 8 * n as u32) {
            if prev.is_some_and(|(pp, pl)| pp + u32::from(pl) != p) {
                break;
            }
            prev = Some((p, l));
            n += 1;
        }
        if n >= MIN_RECORDS {
            out.push(StrTable { base: addr, records: n });
            addr += 8 * n as u32;
        } else {
            addr += 4;
        }
    }
    out
}

/// Word tables of zero or string-table addresses, at least eight non-zero entries, trimmed to the first and last non-zero.
#[must_use]
pub fn page_tables(img: &AppImage<'_>, tables: &[StrTable]) -> Vec<StrPageTable> {
    let starts: BTreeSet<u32> = tables.iter().map(|t| t.base).collect();
    let mut out = Vec::new();
    let mut addr = img.base().next_multiple_of(4);
    while addr.saturating_add(4) <= img.end() {
        let w = img.u32(addr).unwrap_or(0);
        if !starts.contains(&w) {
            addr += 4;
            continue;
        }
        let (mut n, mut last, mut nz) = (0u32, 0u32, BTreeSet::new());
        let mut count = 0usize;
        while let Some(v) = img.u32(addr + 4 * n).filter(|v| *v == 0 || starts.contains(v)) {
            if v != 0 {
                last = n;
                count += 1;
                nz.insert(v);
            }
            n += 1;
        }
        if count >= MIN_PAGE_ENTRIES && nz.len() >= 2 {
            out.push(StrPageTable { first: addr, entries: last as usize + 1, non_zero: count, distinct: nz.len() });
        }
        addr += 4 * n.max(1);
    }
    out
}

/// The addresses the code loads a UI-state index from when it indexes one of `tables`: address, access sites and the table
/// base the first site uses (the real index-0 address, which may precede the first non-zero entry).
#[must_use]
pub fn state_candidates(a: &Anchors, tables: &[StrPageTable]) -> Vec<(u32, usize, u32)> {
    let mut counts: std::collections::BTreeMap<u32, (usize, u32)> = std::collections::BTreeMap::new();
    for (_, base, src) in &a.index_sources {
        if tables.iter().any(|t| (t.first.saturating_sub(4 * 64)..t.first + 4 * t.entries as u32).contains(base)) {
            counts.entry(*src).or_insert((0, *base)).0 += 1;
        }
    }
    let mut v: Vec<_> = counts.into_iter().map(|(src, (n, base))| (src, n, base)).collect();
    v.sort_by_key(|(_, n, _)| std::cmp::Reverse(*n));
    v
}

/// The constants the code stores to `addr` (the UI-state values the application writes), the store site count and how
/// many of those sites store a value the sweep could not resolve to a constant.
#[must_use]
pub fn stored_values(a: &Anchors, addr: u32) -> (BTreeSet<i64>, usize, usize) {
    let sites: Vec<_> = a.stores.iter().filter(|s| s.addr == addr).collect();
    (sites.iter().filter_map(|s| s.value).collect(), sites.len(), sites.iter().filter(|s| s.value.is_none()).count())
}
