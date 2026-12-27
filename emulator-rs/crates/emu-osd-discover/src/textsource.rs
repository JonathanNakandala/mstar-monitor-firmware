//! The `text_source` block a candidate map would carry for a board whose menu text is application glyph cells (KTC
//! M27P20P, Cooler Master GP27U): table addresses, counts and grades, never table bytes. A proposal for `emu.osd.map/1`
//! (the schema does not have the field yet); `menutext` finds the tables, this only describes them.

use crate::menutext::{COLS, Glyph, Glyphs, Mem, ROWS, StringTable, decode_strings};
use serde_json::{Value, json};
use std::collections::BTreeSet;

/// Per string table: languages, strings per language (the set seen across languages) and blob bytes.
fn table_json(t: &StringTable, m: &Mem, used: &mut BTreeSet<u16>, beyond: &mut usize, glyphs: usize) -> Value {
    let mut counts = BTreeSet::new();
    for &(p, l) in &t.langs {
        let strings = m.slice(p, usize::from(l)).map(decode_strings).unwrap_or_default();
        counts.insert(strings.len());
        for id in strings.iter().flatten() {
            used.insert(*id);
            *beyond += usize::from(usize::from(*id) >= glyphs);
        }
    }
    json!({
        "at": format!("{:#x}", t.at),
        "languages": t.langs.len(),
        "strings_per_language": counts,
        "bytes": t.langs.iter().map(|x| usize::from(x.1)).sum::<usize>(),
    })
}

/// The block: glyph tables, string tables, page tables (UI state byte value to string table), and the cross checks.
#[must_use]
pub fn describe(g: &Glyphs, m: &Mem, tables: &[StringTable], pages: &[(u32, Vec<u32>)]) -> Value {
    let (mut used, mut beyond) = (BTreeSet::new(), 0usize);
    let tj: Vec<Value> = tables.iter().map(|t| table_json(t, m, &mut used, &mut beyond, g.count)).collect();
    let ink = (0..g.count).filter_map(|i| g.glyph(m, i)).filter(Glyph::header_matches_ink).count();
    let blank = (0..g.count).filter_map(|i| g.glyph(m, i)).filter(|x| x.rows.iter().all(|&r| r == 0)).count();
    let pj: Vec<Value> = pages
        .iter()
        .map(|(at, v)| {
            let map: Vec<Value> = v
                .iter()
                .enumerate()
                .filter(|&(_, &t)| t != 0)
                .map(|(state, t)| json!({"ui_state": state, "table": format!("{t:#x}")}))
                .collect();
            json!({"at": format!("{at:#x}"), "entries": v.len(), "states": map})
        })
        .collect();
    json!({
        "kind": "application-glyph-cells",
        "cell": {"w": COLS, "h": ROWS},
        "glyphs": {
            "offsets_at": format!("{:#x}", g.offsets_at),
            "records_at": format!("{:#x}", g.records_at),
            "count": g.count,
            "header_matches_ink": ink,
            "blank": blank,
        },
        "string_tables": tj,
        "page_tables": pj,
        "distinct_glyph_ids_used": used.len(),
        "glyph_ids_beyond_table": beyond,
        "encoding": {"end_of_string": 0, "page_escape": "0xff then a byte (low nibble is the page)", "glyph_id": "page * 256 + code byte"},
    })
}
