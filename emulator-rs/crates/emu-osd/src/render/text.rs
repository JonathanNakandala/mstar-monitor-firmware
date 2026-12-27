//! Text placement and glyph painting (port of `paint.py` `layout_text` and `draw_text`): glyph advance is the right edge
//! of the ink box plus the record's gap, alignment by the text attribute, "..." when the string is wider than its box.

use super::canvas::{Canvas, q555};
use crate::res::{Font, Resources};

const MIDDLE: u8 = 2;
const RIGHT: u8 = 4;
const MIDDLE_WH: u8 = 8;
const RIGHT_MIDDLE_H: u8 = 0x20;

/// One placed glyph: its font, glyph index and pen advance.
struct Cell<'a> {
    font: &'a Font,
    idx: usize,
    advance: i32,
}

/// The fields of a dynamic text record (16 bytes) and of a static one (12 bytes) that painting uses.
pub struct TextStyle {
    /// Font id (3, 4 or 5).
    pub font: u32,
    /// ARGB colour.
    pub colour: u32,
    /// Text attribute (alignment).
    pub attrib: u8,
    /// Flag byte (bit 0x40: the gap byte applies).
    pub flag: u8,
    /// Gap between glyphs.
    pub dis: u8,
}

fn layout<'a>(fallbacks: &[&'a Font], text: &str, font: &'a Font, gap: i32) -> Vec<Cell<'a>> {
    let mut cells = Vec::new();
    for ch in text.chars() {
        let code = ch as u32;
        let own = (code >= 32).then(|| font.index(code)).flatten();
        let (f, idx) = match own {
            Some(i) => (font, i),
            None if code >= 32 => match fallbacks.iter().find_map(|f| f.index(code).map(|i| (*f, i))) {
                Some(found) => found,
                None => continue,
            },
            None => continue,
        };
        let adv = f.bbox.get(idx).map_or(0, |b| i32::from(b[1]));
        cells.push(Cell { font: f, idx, advance: (if adv == 0 { 6 } else { adv }) + gap });
    }
    cells
}

/// Draws `text` in the rectangle `(x, y, w, h)`, clipped to it; returns the x where the text starts.
pub(super) fn draw_text(
    cv: &mut Canvas,
    res: &Resources,
    text: &str,
    lang: usize,
    r: (i32, i32, i32, i32),
    st: &TextStyle,
) -> i32 {
    let (x, y, w, h) = r;
    let Some(font) = res.font(st.font, lang) else { return x };
    let rgb = [q555(st.colour >> 16), q555(st.colour >> 8), q555(st.colour)];
    let gap = if st.flag & 0x40 != 0 { i32::from(st.dis) } else { 0 };
    let fallbacks = res.fallbacks(st.font, lang);
    let mut cells = layout(&fallbacks, text, font, gap);
    let mut tw: i32 = cells.iter().map(|c| c.advance).sum();
    if tw > w && !cells.is_empty() {
        let dots = layout(&fallbacks, "...", font, gap);
        let dw: i32 = dots.iter().map(|c| c.advance).sum();
        let (mut keep, mut acc) = (Vec::new(), 0);
        for c in cells {
            if acc + c.advance + dw > w {
                break;
            }
            acc += c.advance;
            keep.push(c);
        }
        keep.extend(dots);
        (cells, tw) = (keep, acc + dw);
    }
    let mut cx = match st.attrib {
        MIDDLE | MIDDLE_WH => x + (w - tw).div_euclid(2),
        RIGHT | RIGHT_MIDDLE_H => x + w - tw,
        _ => x,
    };
    let start = cx;
    let ch = cells.first().map_or(0, |c| c.font.height as i32);
    let cy = y + (h - ch).div_euclid(2);
    let clip = cv.clipped(x, y, w, h, (0, 0, cv.w as i32, cv.h as i32));
    let top = (1u32 << font.bpp) - 1;
    for c in &cells {
        for row in 0..c.font.height {
            let yy = cy + row as i32;
            if yy < clip.1 || yy >= clip.3 {
                continue;
            }
            for col in 0..c.font.width {
                let v = u32::from(c.font.pixel(c.idx, col, row));
                let xx = cx + col as i32;
                if v != 0 && xx >= clip.0 && xx < clip.2 {
                    cv.blend_px(xx, yy, rgb, 255 * v / top);
                }
            }
        }
        cx += c.advance;
    }
    start
}
