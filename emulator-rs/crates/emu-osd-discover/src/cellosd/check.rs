//! Cross-check of the engine model against the independent glyph decode: a menu string composed from the
//! application's glyph table must appear, pixel for pixel, in the one-bit cells of a window.

use super::engine::{CELL_H, CELL_W, Engine};

/// The set pixels of a window's one-bit cells (0 or 1 a pixel), with the mask's width and height.
#[must_use]
pub fn ink(e: &Engine, window: usize) -> (usize, usize, Vec<u8>) {
    let win = e.window(window);
    let (cols, rows) = win.cells();
    let (w, h) = (cols * CELL_W, rows * CELL_H);
    let mut m = vec![0; w * h];
    for r in 0..rows {
        for c in 0..cols {
            let code = e.code[(win.base + r * win.width + c) & 0xffff];
            let Some(g) = e.glyph(code).filter(|_| e.depth(code) == 1) else { continue };
            for (y, row) in g.iter().enumerate() {
                for (x, &p) in row.iter().enumerate() {
                    m[(r * CELL_H + y) * w + c * CELL_W + x] = p;
                }
            }
        }
    }
    (w, h, m)
}

/// Where `strip` (`sw` wide, a cell row high, non-zero is ink) appears in the mask, on a cell row. A strip without ink
/// matches nowhere.
#[must_use]
pub fn find(mask: (usize, usize, &[u8]), sw: usize, strip: &[u8]) -> Option<(usize, usize)> {
    let (w, h, m) = mask;
    if sw == 0 || sw > w || strip.len() != sw * CELL_H || strip.iter().all(|&p| p == 0) {
        return None;
    }
    (0..h / CELL_H).map(|r| r * CELL_H).find_map(|y0| {
        (0..=w - sw)
            .find(|&x0| {
                (0..CELL_H).all(|y| (0..sw).all(|x| (strip[y * sw + x] != 0) == (m[(y0 + y) * w + x0 + x] != 0)))
            })
            .map(|x0| (x0, y0))
    })
}
