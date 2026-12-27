//! Where the KTC M27P20P and Cooler Master GP27U menu text lives, found by structure in the application's memory (no
//! address is hard coded). Three tables, all read by the application at run time:
//!
//! * a glyph offset table (`u16` per glyph id, strictly increasing, starting at 0, one more entry than glyphs) and a glyph
//!   record table behind it: each record is a header half word (left bearing in the high nibble, right bearing in the low
//!   nibble of its low byte) followed by run-length rows, a half word per run (count in the top nibble, a 12 bit row bitmap,
//!   most significant bit leftmost), together exactly 18 rows of 12 pixels;
//! * string record tables: per language one 8-byte record (pointer, `u16` length, 2 pad bytes), the language blobs contiguous;
//!   a blob is a list of strings of glyph code bytes, `0` ends a string, `0xff` then a byte selects the glyph page (page times
//!   256 plus the code byte is the glyph id);
//! * a page table: one pointer (or 0) per UI state byte value, naming the string record table of that menu page.
//!
//! The finders (`find`) only look at bytes; nothing from them is printed or stored. Grades are in an earlier study.

mod find;

pub use find::{StringTable, find_glyphs, find_page_tables, find_string_tables};

/// Glyph cell width in pixels.
pub const COLS: usize = 12;
/// Glyph cell height in rows.
pub const ROWS: usize = 18;

/// A read-only view of application memory.
#[derive(Clone, Copy, Debug)]
pub struct Mem<'a> {
    /// Address of the first byte.
    pub base: u32,
    /// The bytes.
    pub bytes: &'a [u8],
}

impl<'a> Mem<'a> {
    /// A view of `bytes` that starts at `base`.
    #[must_use]
    pub const fn new(base: u32, bytes: &'a [u8]) -> Self {
        Self { base, bytes }
    }

    /// Little-endian half word at `addr`.
    #[must_use]
    pub fn u16(&self, addr: u32) -> Option<u16> {
        let o = addr.checked_sub(self.base)? as usize;
        Some(u16::from_le_bytes(self.bytes.get(o..o + 2)?.try_into().ok()?))
    }

    /// Little-endian word at `addr`.
    #[must_use]
    pub fn u32(&self, addr: u32) -> Option<u32> {
        let o = addr.checked_sub(self.base)? as usize;
        Some(u32::from_le_bytes(self.bytes.get(o..o + 4)?.try_into().ok()?))
    }

    /// `len` bytes at `addr`.
    #[must_use]
    pub fn slice(&self, addr: u32, len: usize) -> Option<&'a [u8]> {
        let o = addr.checked_sub(self.base)? as usize;
        self.bytes.get(o..o.checked_add(len)?)
    }

    /// Whether `addr` lies inside the view.
    #[must_use]
    pub fn has(&self, addr: u32) -> bool {
        addr >= self.base && ((addr - self.base) as usize) < self.bytes.len()
    }
}

/// One glyph: its bearings and 18 rows of 12 bits (bit 11 is the leftmost pixel).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Glyph {
    /// Header half word as stored.
    pub header: u16,
    /// The 18 row bitmaps.
    pub rows: [u16; ROWS],
}

impl Glyph {
    /// Blank columns trimmed on the left and right (high and low nibble of the header's low byte).
    #[must_use]
    pub const fn bearings(&self) -> (u8, u8) {
        (((self.header >> 4) & 0xf) as u8, (self.header & 0xf) as u8)
    }

    /// Whether the header equals the bearings measured from the ink (false for a blank glyph, which has no ink).
    #[must_use]
    pub fn header_matches_ink(&self) -> bool {
        let ink = self.rows.iter().fold(0u16, |a, r| a | r);
        if ink == 0 {
            return false;
        }
        let (l, r) = (ink.leading_zeros() as u16 - 4, ink.trailing_zeros() as u16);
        self.header == ((l << 4) | r)
    }
}

/// Decodes one record (header, then runs until the rows are 18). `None` unless the runs add up to exactly 18 rows.
#[must_use]
pub fn decode_record(words: &[u16]) -> Option<Glyph> {
    let (&header, runs) = words.split_first()?;
    let (mut rows, mut n) = ([0u16; ROWS], 0usize);
    for &e in runs {
        let c = usize::from(e >> 12);
        if c == 0 || n + c > ROWS {
            return None;
        }
        rows[n..n + c].fill(e & 0xfff);
        n += c;
    }
    (n == ROWS).then_some(Glyph { header, rows })
}

/// The located glyph tables.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Glyphs {
    /// Address of the offset table.
    pub offsets_at: u32,
    /// Address of the first record.
    pub records_at: u32,
    /// Number of glyphs (offset table entries minus the end entry).
    pub count: usize,
}

impl Glyphs {
    /// Glyph `id`, if its record decodes.
    #[must_use]
    pub fn glyph(&self, m: &Mem, id: usize) -> Option<Glyph> {
        if id >= self.count {
            return None;
        }
        let o = |i: usize| m.u16(self.offsets_at + 2 * i as u32).map(u32::from);
        let (a, b) = (o(id)?, o(id + 1)?);
        let words: Option<Vec<u16>> = (a..b).map(|k| m.u16(self.records_at + 2 * k)).collect();
        decode_record(&words?)
    }

    /// Pixel advance of a glyph: 12 minus the two bearings.
    #[must_use]
    pub fn advance(g: &Glyph) -> usize {
        let (l, r) = g.bearings();
        COLS.saturating_sub(usize::from(l) + usize::from(r))
    }
}

/// Splits a language blob into strings of glyph ids (`0` ends a string, `0xff` and a byte select the glyph page).
#[must_use]
pub fn decode_strings(blob: &[u8]) -> Vec<Vec<u16>> {
    let (mut out, mut cur, mut page, mut i) = (vec![], vec![], 0u16, 0usize);
    while let Some(&b) = blob.get(i) {
        match b {
            0xff => {
                page = u16::from(blob.get(i + 1).copied().unwrap_or(0) & 0xf);
                i += 2;
                continue;
            }
            0 => out.push(std::mem::take(&mut cur)),
            c => cur.push(page * 256 + u16::from(c)),
        }
        i += 1;
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

/// Renders glyph ids as 18 rows of text (`#` ink, `.` blank), each glyph trimmed by its bearings. Glyphs that do not decode are skipped.
#[must_use]
pub fn render(g: &Glyphs, m: &Mem, ids: &[u16]) -> Vec<String> {
    let mut rows = vec![String::new(); ROWS];
    for gl in ids.iter().filter_map(|&i| g.glyph(m, usize::from(i))) {
        let (l, _) = gl.bearings();
        for (row, text) in gl.rows.iter().zip(rows.iter_mut()) {
            (usize::from(l)..usize::from(l) + Glyphs::advance(&gl))
                .for_each(|c| text.push(if row >> (COLS - 1 - c) & 1 == 1 { '#' } else { '.' }));
        }
    }
    rows
}
