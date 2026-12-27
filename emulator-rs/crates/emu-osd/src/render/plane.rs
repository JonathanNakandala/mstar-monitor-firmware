//! The Samsung's way of showing: each page draws into a plane of its root window's size and presents
//! rectangles of it. Where the plane sits on the panel is not modelled [U]: a plane smaller than the frame is centred in
//! it, a larger one starts at its top left. Magenta is the plane's key colour [I], and pictures repeat over a rectangle
//! larger than themselves (the menu's middle pieces are narrow strips) [I].

use super::Canvas;
use crate::res::Rgba;

/// The key colour: `ffff00ff`.
pub(super) const KEY: [u8; 3] = [255, 0, 255];

/// Repeats `bm` over the rectangle, clipped to it. A picture with no visible pixel at all erases the rectangle (the source
/// list clears the space above itself with one) [I]. Otherwise alpha blends over an opaque pixel; over a transparent or key pixel it
/// is all or nothing. A key pixel of the picture is written as it is (the present makes it transparent).
pub(super) fn tile(cv: &mut Canvas, bm: &Rgba, r: (i32, i32, i32, i32)) {
    let (x0, y0, x1, y1) = cv.clipped(r.0, r.1, r.2, r.3, (0, 0, cv.w as i32, cv.h as i32));
    if bm.w == 0 || bm.h == 0 {
        return;
    }
    if bm.px.chunks_exact(4).all(|p| p[3] == 0) {
        for y in y0..y1 {
            let a = 4 * (y as usize * cv.w + x0 as usize);
            cv.buf[a..a + 4 * (x1 - x0).max(0) as usize].fill(0);
        }
        return;
    }
    for y in y0..y1 {
        let sy = (y - r.1) as usize % bm.h;
        for x in x0..x1 {
            let s = 4 * (sy * bm.w + (x - r.0) as usize % bm.w);
            let Some(p) = bm.px.get(s..s + 4).filter(|p| p[3] != 0) else { continue };
            let d = 4 * (y as usize * cv.w + x as usize);
            let under = &mut cv.buf[d..d + 4];
            let a = u32::from(p[3]);
            if under[3] == 0 || under[..3] == KEY || p[..3] == KEY {
                if a >= 128 {
                    under.copy_from_slice(&[p[0], p[1], p[2], 255]);
                }
                continue;
            }
            for k in 0..3 {
                under[k] = ((u32::from(p[k]) * a + u32::from(under[k]) * (255 - a)) / 255) as u8;
            }
            under[3] = 255;
        }
    }
}

/// Copies the rectangle (x, y, w, h) of `from` into `to`, within `limit`; a pixel of the key colour comes out transparent.
pub(super) fn copy_keyed(from: &Canvas, to: &mut Canvas, r: [i32; 4], limit: (usize, usize), key: Option<[u8; 3]>) {
    let (x0, y0, x1, y1) = to.clipped(r[0], r[1], r[2], r[3], (0, 0, limit.0 as i32, limit.1 as i32));
    if x1 <= x0 || y1 <= y0 {
        return;
    }
    let n = 4 * (x1 - x0) as usize;
    for y in y0..y1 {
        let a = 4 * (y as usize * to.w + x0 as usize);
        let row = &mut to.buf[a..a + n];
        row.copy_from_slice(&from.buf[a..a + n]);
        if let Some(key) = key {
            for p in row.chunks_exact_mut(4).filter(|p| p[3] != 0 && p[..3] == key) {
                p.fill(0);
            }
        }
    }
}

/// The presented picture of the current plane.
pub(super) struct Plane {
    frame: (usize, usize),
    size: (usize, usize),
    front: Canvas,
}

impl Plane {
    /// A plane in `frame`; `canvas` is the largest a plane can be.
    pub(super) fn new(frame: (u32, u32), canvas: (usize, usize)) -> Self {
        let frame = (frame.0 as usize, frame.1 as usize);
        Self { frame, size: frame, front: Canvas::new(canvas.0, canvas.1) }
    }

    /// The same plane with nothing on it.
    pub(super) fn blank(&self) -> Self {
        Self { frame: self.frame, size: self.frame, front: Canvas::new(self.front.w, self.front.h) }
    }

    pub(super) fn clear(&mut self) {
        self.front.clear();
    }

    /// Takes the size of a page's root window; true (and cleared) if it differs from the current one.
    pub(super) fn resize(&mut self, size: (i32, i32)) -> bool {
        let size = (size.0.max(0) as usize, size.1.max(0) as usize);
        let other = size != self.size;
        if other {
            self.size = size;
            self.clear();
        }
        other
    }

    /// A present of the back buffer; a rectangle in screen coordinates (outside the plane) does nothing.
    pub(super) fn present(&mut self, back: &Canvas, r: [i32; 4], key: Option<[u8; 3]>) {
        copy_keyed(back, &mut self.front, r, self.size, key);
    }

    /// The presented plane at its place in `out`, the rest transparent.
    pub(super) fn compose(&self, out: &mut Canvas) {
        out.clear();
        let (w, h) = (self.size.0.min(out.w), self.size.1.min(out.h));
        let (dx, dy) = (self.frame.0.saturating_sub(w) / 2, self.frame.1.saturating_sub(h) / 2);
        let w = w.min(out.w - dx.min(out.w));
        for y in 0..h.min(out.h - dy.min(out.h)) {
            let (from, to) = (4 * y * self.front.w, 4 * ((y + dy) * out.w + dx));
            out.buf[to..to + 4 * w].copy_from_slice(&self.front.buf[from..from + 4 * w]);
        }
    }
}
