//! The structure finders: tables are found by what they look like, never by address.

use super::{Glyphs, Mem};

/// Finds the glyph tables: an offset table of at least 200 strictly increasing half words from 0 (steps 1 to 40), with the
/// record table ending 0 to 128 bytes before it such that every record decodes to exactly 18 rows.
#[must_use]
pub fn find_glyphs(m: &Mem) -> Option<Glyphs> {
    let mut a = m.base;
    while a + 6 <= m.base + m.bytes.len() as u32 {
        if m.u16(a) == Some(0) && m.u16(a + 2).is_some_and(|v| v != 0) {
            let (mut n, mut prev) = (1u32, 0u16);
            while let Some(v) = m.u16(a + 2 * n) {
                if v <= prev || v - prev > 40 {
                    break;
                }
                prev = v;
                n += 1;
            }
            if n >= 200 {
                if let Some(g) = tables_at(m, a, n as usize - 1, u32::from(prev)) {
                    return Some(g);
                }
                a += 2 * n;
                continue;
            }
        }
        a += 2;
    }
    None
}

fn tables_at(m: &Mem, offsets_at: u32, count: usize, end: u32) -> Option<Glyphs> {
    (0..=64u32).map(|g| 2 * g).find_map(|gap| {
        let records_at = offsets_at.checked_sub(gap + 2 * end)?;
        let g = Glyphs { offsets_at, records_at, count };
        (0..count).all(|i| g.glyph(m, i).is_some()).then_some(g)
    })
}

/// One string record table: a (pointer, length) per language, the blobs back to back.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StringTable {
    /// Address of the first record.
    pub at: u32,
    /// (blob address, blob length) per language.
    pub langs: Vec<(u32, u16)>,
}

/// Finds string record tables: runs of at least `min_langs` records whose pointers chain (each blob starts where the last ends).
#[must_use]
pub fn find_string_tables(m: &Mem, min_langs: usize) -> Vec<StringTable> {
    let (mut out, mut a) = (vec![], m.base);
    while a + 8 <= m.base + m.bytes.len() as u32 {
        let mut langs: Vec<(u32, u16)> = vec![];
        while let (Some(p), Some(l)) = (m.u32(a + 8 * langs.len() as u32), m.u16(a + 8 * langs.len() as u32 + 4)) {
            let chained = langs.last().is_none_or(|&(q, ql)| q + u32::from(ql) == p);
            if !(m.has(p) && l > 0 && l < 0x800 && chained) {
                break;
            }
            langs.push((p, l));
        }
        if langs.len() >= min_langs {
            let n = langs.len() as u32;
            out.push(StringTable { at: a, langs });
            a += 8 * n;
        } else {
            a += 4;
        }
    }
    out
}

/// Finds page tables: runs of at least 16 words, each 0 or the address of a found string table, at least 8 non-zero.
#[must_use]
pub fn find_page_tables(m: &Mem, tables: &[StringTable]) -> Vec<(u32, Vec<u32>)> {
    let known = |v: u32| v == 0 || tables.iter().any(|t| t.at == v);
    let (mut out, mut a) = (vec![], m.base);
    while a + 4 <= m.base + m.bytes.len() as u32 {
        let mut v: Vec<u32> = vec![];
        while let Some(x) = m.u32(a + 4 * v.len() as u32).filter(|&x| known(x)) {
            v.push(x);
        }
        if v.len() >= 16 && v.iter().filter(|&&x| x != 0).count() >= 8 {
            let n = v.len() as u32;
            out.push((a, v));
            a += 4 * n;
        } else {
            a += 4;
        }
    }
    out
}
