//! The search for the proportional menu font (`T1` offsets and the run-length glyph words).
//!
//! The Python search decodes a glyph again at every candidate position. Here each even offset is decoded once into a
//! table of glyph lengths, and every candidate is checked against the table.

#![allow(clippy::many_single_char_names)] // indices and colour channels

/// Where the two arrays are.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Font {
    /// Application offset of `T1`.
    pub t1_at: usize,
    /// Application offset of the word stream.
    pub w_at: usize,
    /// Number of `T1` entries accepted.
    pub count: usize,
}

const ROWS: u32 = 18;

/// Words the glyph record at each even offset takes (0: it does not decode to exactly 18 rows).
fn lengths(words: &[u16]) -> Vec<u8> {
    (0..words.len())
        .map(|p| {
            let mut rows = 0;
            // at most 18 run words follow the metrics word
            for (n, &v) in words.iter().skip(p + 1).take(ROWS as usize).enumerate() {
                let run = u32::from(v >> 12);
                if run == 0 {
                    return 0;
                }
                rows += run;
                if rows >= ROWS {
                    return if rows == ROWS { n as u8 + 2 } else { 0 };
                }
            }
            0
        })
        .collect()
}

/// End of the glyph at word `p`, in words; `None` when it does not decode.
fn end(table: &[u8], p: usize) -> Option<usize> {
    table.get(p).filter(|&&n| n != 0).map(|&n| p + usize::from(n))
}

/// Entries of `t1` that keep decoding with the stream at word `w`; `None` when the candidate is rejected.
fn check(table: &[u8], w: usize, t1: &[u16]) -> Option<usize> {
    let (&first, &second) = (t1.first()?, t1.get(1)?);
    if end(table, w)? - w != usize::from(second - first) {
        return None;
    }
    // does glyph i end where glyph i + 1 starts? (`None`: it does not decode, which rejects `w` altogether)
    let step = |i: usize| -> Option<bool> {
        let at = w + usize::from(*t1.get(i)?);
        Some(end(table, at)? - w == usize::from(*t1.get(i + 1)?))
    };
    let last = t1.len() - 1;
    for i in 1..last.min(12) {
        if !step(i)? {
            return None;
        }
    }
    let mut n = 0;
    for i in 0..last {
        if !step(i)? {
            break;
        }
        n = i + 1;
    }
    Some(n)
}

/// The first `T1` candidate (a `u16` run that starts at 0 and rises in steps of 2 to 40) with a word stream that
/// decodes it over at least `min_glyphs` glyphs, and the first such stream.
#[must_use]
pub fn find(app: &[u8], min_glyphs: usize) -> Option<Font> {
    let words: Vec<u16> = app.as_chunks::<2>().0.iter().map(|&c| u16::from_le_bytes(c)).collect();
    let n = words.len();
    let step_ok = |a: u16, b: u16| (2..=40).contains(&(i32::from(b) - i32::from(a)));
    let mut table = Vec::new();
    let mut i = 0;
    while i + min_glyphs < n {
        let (Some(&a), Some(&b)) = (words.get(i), words.get(i + 1)) else {
            break;
        };
        if a != 0 || !(2..=40).contains(&b) {
            i += 1;
            continue;
        }
        let mut j = i + 1;
        while let (Some(&prev), Some(&here)) = (words.get(j - 1), words.get(j))
            && step_ok(prev, here)
        {
            j += 1;
        }
        if j - i < min_glyphs {
            i += 1;
            continue;
        }
        let t1 = words.get(i..j)?;
        if table.is_empty() {
            table = lengths(&words);
        }
        // byte offsets w in range(0, len(app) - 2 * t1[-1], 2)
        let top = app.len().saturating_sub(2 * usize::from(*t1.last()?)).div_ceil(2);
        for w in 0..top {
            match check(&table, w, t1) {
                Some(count) if count >= min_glyphs => {
                    return Some(Font { t1_at: 2 * i, w_at: 2 * w, count: count + 1 });
                }
                _ => {}
            }
        }
        i = j;
    }
    None
}
