//! The `text_source` block of a map and the source built from it: menu text that lives in the application as glyph cells
//! (KTC M27P20P, Cooler Master GP27U). The map holds addresses; the bytes come from the machine's memory after the boot (the
//! tables are read-only data of the application image, nothing is read from a partition).

use crate::glyphcell::{Glyph, Glyphs, Mem, decode_strings};
use serde_json::Value;
use sha2::{Digest, Sha256};

/// A 32-bit number written as a JSON number or a `0x` string.
fn word(v: &Value) -> Option<u32> {
    match v {
        Value::Number(n) => n.as_u64().and_then(|n| u32::try_from(n).ok()),
        Value::String(s) => s.strip_prefix("0x").map_or_else(|| s.parse().ok(), |h| u32::from_str_radix(h, 16).ok()),
        _ => None,
    }
}

/// What the map says about the text tables (`text_source`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TextSourceSpec {
    /// Glyph offset table, glyph record table and glyph count.
    pub glyphs: (u32, u32, usize),
    /// String tables: address and number of languages.
    pub tables: Vec<(u32, usize)>,
    /// `(UI state byte, string table address)` of the page table.
    pub pages: Vec<(u32, u32)>,
    /// The language selector byte of the application, if known.
    pub language_byte: Option<u32>,
    /// Index of the English blob.
    pub english: usize,
    /// Integer zoom of a 12 x 18 cell on the canvas (inferred).
    pub zoom: u32,
}

impl TextSourceSpec {
    /// Reads the block.
    ///
    /// # Errors
    /// A text naming the missing or malformed field.
    pub fn parse(v: &Value) -> Result<Self, String> {
        let bad = |p: &str| format!("emu.osd.map/1: text_source.{p} missing or malformed");
        if v.get("kind").and_then(Value::as_str) != Some("application-glyph-cells") {
            return Err(bad("kind"));
        }
        let g = v.get("glyphs").ok_or_else(|| bad("glyphs"))?;
        let at = |k: &str| g.get(k).and_then(word).ok_or_else(|| bad(&format!("glyphs.{k}")));
        let list = |k: &str| v.get(k).and_then(Value::as_array).ok_or_else(|| bad(k));
        let tables = list("string_tables")?
            .iter()
            .map(|t| Some((word(t.get("at")?)?, usize::try_from(word(t.get("languages")?)?).ok()?)))
            .collect::<Option<Vec<_>>>()
            .ok_or_else(|| bad("string_tables"))?;
        let page = list("page_tables")?.first().ok_or_else(|| bad("page_tables"))?;
        let pages = page
            .get("states")
            .and_then(Value::as_array)
            .and_then(|s| s.iter().map(|e| Some((word(e.get("ui_state")?)?, word(e.get("table")?)?))).collect())
            .ok_or_else(|| bad("page_tables.states"))?;
        let lang = v.get("language");
        Ok(Self {
            glyphs: (at("offsets_at")?, at("records_at")?, at("count")? as usize),
            tables,
            pages,
            language_byte: lang.and_then(|l| l.get("byte")).and_then(word),
            english: lang.and_then(|l| l.get("english_index")).and_then(word).unwrap_or(0) as usize,
            zoom: v
                .get("zoom")
                .and_then(|z| z.get("value"))
                .and_then(word)
                .filter(|z| (1..=16).contains(z))
                .unwrap_or(4),
        })
    }
}

/// The text source: the spec and a copy of the application bytes it spans.
#[derive(Clone, Debug)]
pub struct TextSource {
    /// The block this was built from.
    pub spec: TextSourceSpec,
    base: u32,
    bytes: Vec<u8>,
}

impl TextSource {
    /// Builds a source over `bytes` that start at address `base` (a test, or memory already read).
    #[must_use]
    pub const fn new(spec: TextSourceSpec, base: u32, bytes: Vec<u8>) -> Self {
        Self { spec, base, bytes }
    }

    /// Copies the span the tables occupy out of the machine's memory (side-effect-free reads).
    ///
    /// # Errors
    /// A table address that is not memory.
    pub fn load(m: &emu_machine::Machine, spec: TextSourceSpec) -> Result<Self, String> {
        let rd = |a: u32, n: usize| m.read_memory(a, n).map_err(|e| format!("text_source: {a:#x}: {e}"));
        let (offs, recs, count) = spec.glyphs;
        let mut span = (recs.min(offs), offs + 2 * (count as u32 + 1));
        for &(at, langs) in &spec.tables {
            let r = rd(at, 8 * langs)?;
            for c in r.chunks_exact(8) {
                let (p, l) =
                    (u32::from_le_bytes([c[0], c[1], c[2], c[3]]), u32::from(u16::from_le_bytes([c[4], c[5]])));
                span = (span.0.min(at).min(p), span.1.max(at + 8 * langs as u32).max(p + l));
            }
        }
        span = (span.0, span.1.max(span.0));
        let mut bytes = Vec::with_capacity((span.1 - span.0) as usize);
        let mut a = span.0;
        while a < span.1 {
            let n = (span.1 - a).min(0x1_0000);
            bytes.extend(rd(a, n as usize)?);
            a += n;
        }
        Ok(Self { spec, base: span.0, bytes })
    }

    fn mem(&self) -> Mem<'_> {
        Mem::new(self.base, &self.bytes)
    }

    /// The strings (glyph ids) of the page of UI state `ui`, in language `lang`; `None` if the state has no page or the language
    /// does not exist.
    #[must_use]
    pub fn page_strings(&self, ui: u32, lang: usize) -> Option<Vec<Vec<u16>>> {
        let table = self.spec.pages.iter().find(|p| p.0 == ui)?.1;
        let (_, langs) = *self.spec.tables.iter().find(|t| t.0 == table)?;
        let m = self.mem();
        let rec = table + 8 * u32::try_from(lang).ok().filter(|&l| (l as usize) < langs)?;
        let (p, l) = (m.u32(rec)?, m.u16(rec + 4)?);
        Some(decode_strings(m.slice(p, usize::from(l))?))
    }

    /// Glyph `id`, if it decodes.
    #[must_use]
    pub fn glyph(&self, id: u16) -> Option<Glyph> {
        let (offsets_at, records_at, count) = self.spec.glyphs;
        Glyphs { offsets_at, records_at, count }.glyph(&self.mem(), usize::from(id))
    }

    /// Width in cell pixels of a string (sum of the glyph advances).
    #[must_use]
    pub fn width(&self, ids: &[u16]) -> usize {
        ids.iter().filter_map(|&i| self.glyph(i)).map(|g| Glyphs::advance(&g)).sum()
    }

    /// A string as one pixel per byte (0 or 1), 18 rows of `width`: glyph ink widths side by side, a blank column before every
    /// glyph but the first whose header word has bit 15 clear (the spacing the renderer uses). Returns `(width, pixels)`.
    #[must_use]
    pub fn strip(&self, ids: &[u16]) -> (usize, Vec<u8>) {
        let glyphs: Vec<Glyph> = ids.iter().filter_map(|&i| self.glyph(i)).collect();
        let cols = |(n, g): (usize, &Glyph)| usize::from(n > 0 && g.header & 0x8000 == 0) + Glyphs::advance(g);
        let w: usize = glyphs.iter().enumerate().map(cols).sum();
        let mut px = vec![0u8; 18 * w];
        let mut x = 0;
        for (n, g) in glyphs.iter().enumerate() {
            x += usize::from(n > 0 && g.header & 0x8000 == 0);
            let l = usize::from(g.bearings().0);
            for (r, row) in g.rows.iter().enumerate() {
                for c in 0..Glyphs::advance(g) {
                    px[r * w + x + c] = u8::from(row >> (11 - (l + c)) & 1 == 1);
                }
            }
            x += Glyphs::advance(g);
        }
        (w, px)
    }

    /// SHA-256 over the text of every page of the page table in language `lang`: per UI state (ascending, once), per string,
    /// `ui`, string index and strip width as little-endian words, then the strip pixels. The reference emulator computes the same.
    #[must_use]
    pub fn digest(&self, lang: usize) -> String {
        let mut states: Vec<u32> = self.spec.pages.iter().map(|p| p.0).collect();
        states.sort_unstable();
        states.dedup();
        let mut h = Sha256::new();
        for ui in states {
            for (i, ids) in self.page_strings(ui, lang).unwrap_or_default().iter().enumerate() {
                let (w, px) = self.strip(ids);
                for n in [ui, i as u32, w as u32] {
                    h.update(n.to_le_bytes());
                }
                h.update(&px);
            }
        }
        crate::log::hex(&h.finalize())
    }
}
