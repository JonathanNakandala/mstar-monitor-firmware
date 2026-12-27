//! The window table of the renderer. `ShowWindow`, `MoveWindow` and the page's position records (`Entry::Geom`:
//! parent id and x, y, w, h of `WINDOWPOSDATA`, logged for a window and its descendants when it is shown) are in the log; a
//! draw is not tagged with its window, so it is attributed by geometry [I]: the topmost shown window whose rectangle is exactly
//! the draw's, else the topmost shown window that contains the draw, else (a window with no record, whose size is not known
//! yet) one whose position is exactly the draw's origin (its first paint is its own background: the size is that rectangle's).
//! Everything else goes to the base layer. Position of a window [I]: its own `MoveWindow` if it had one, else its parent's
//! position plus the difference of the two records (a child follows a moved parent; a parent with no record is at (0, 0) of its
//! own record, or at its move), else the record. A window has its own surface, so a move relocates its content and a child
//! (a row icon) survives its parent's repaint. Show and hide act on the ids up to `last` (the position table's last
//! descendant). Z order is the id order (parents first). Rules shared with the reference emulator's `render_log`, written independently.

use super::canvas::Canvas;

/// The GOP colour key: the OSD plane's key colour is the ARGB1555 value 0x0420 (R 1, G 1, B 0 in 5 bits, 8, 8, 0 widened),
/// set at the GDI initialiser (`0x293cdc`: `0x2a6736(0x420)`, a function that "sets the key colour from an ARGB1555 value and sets
/// bit 11 of the plane config", index name `gop_enable_colour_key`) [I]; the same initialiser clears the whole buffer to
/// `ff080800`, and the shortcut tiles' corner pixels and window 2's background fill have this exact colour. The GOP shows the
/// video through a pixel of the key colour, so such a pixel is left transparent in the picture.
pub(super) const KEY: [u8; 3] = [8, 8, 0];

/// A rectangle `(x0, y0, x1, y1)` in screen pixels.
pub(super) type Area = (i32, i32, i32, i32);

/// One window.
pub(super) struct Win {
    pub(super) x: i32,
    pub(super) y: i32,
    pub(super) shown: bool,
    /// Surface; `None` until a record or the first paint tells the size.
    pub(super) surf: Option<Canvas>,
    /// Position record: parent id and x, y, w, h.
    rec: Option<(u32, [i32; 4])>,
    /// Position of its own `MoveWindow`.
    moved: Option<(i32, i32)>,
}

impl Win {
    fn area(&self) -> Option<Area> {
        self.surf.as_ref().map(|s| (self.x, self.y, self.x + s.w as i32, self.y + s.h as i32))
    }
}

/// The windows in id order, and the screen areas that changed since the last composite.
#[derive(Default)]
pub(super) struct Windows {
    list: Vec<(u32, Win)>,
    dirty: Vec<Area>,
    /// Show the key colour as it is (a debugging view; the default makes it transparent).
    pub(super) raw_key: bool,
}

const MAX_DIRTY: usize = 48;

impl Windows {
    fn at(&mut self, hwnd: u32) -> &mut Win {
        let i = match self.list.binary_search_by_key(&hwnd, |w| w.0) {
            Ok(i) => i,
            Err(i) => {
                let w = Win { x: 0, y: 0, shown: false, surf: None, rec: None, moved: None };
                self.list.insert(i, (hwnd, w));
                i
            }
        };
        &mut self.list[i].1
    }

    /// Marks an area as changed.
    pub(super) fn touch(&mut self, a: Area) {
        if a.2 > a.0 && a.3 > a.1 {
            if self.dirty.len() >= MAX_DIRTY {
                let u = self.dirty.iter().fold(a, |u, d| (u.0.min(d.0), u.1.min(d.1), u.2.max(d.2), u.3.max(d.3)));
                self.dirty = vec![u];
            } else {
                self.dirty.push(a);
            }
        }
    }

    /// `ShowWindow`: the window and the ids up to `last` (its descendants, from the position table) are shown or hidden.
    pub(super) fn show(&mut self, hwnd: u32, on: bool, last: Option<u32>) {
        self.at(hwnd);
        let end = last.unwrap_or(hwnd).max(hwnd);
        let mut areas = Vec::new();
        for (_, w) in self.list.iter_mut().filter(|(id, _)| (hwnd..=end).contains(id)) {
            if w.shown != on {
                w.shown = on;
                areas.extend(w.area());
            }
        }
        for a in areas {
            self.touch(a);
        }
        if on {
            self.relayout();
        }
    }

    /// A position record: the window's parent and rectangle. A rectangle with a size gives the window its surface.
    pub(super) fn geom(&mut self, hwnd: u32, parent: u32, rect: [i32; 4]) {
        let w = self.at(hwnd);
        w.rec = Some((parent, rect));
        let size = (rect[2] > 0 && rect[3] > 0).then(|| (rect[2] as usize, rect[3] as usize));
        if size != w.surf.as_ref().map(|s| (s.w, s.h)) {
            let old = w.shown.then(|| w.area()).flatten();
            w.surf = size.map(|(sw, sh)| Canvas::new(sw, sh));
            if let Some(a) = old {
                self.touch(a);
            }
        }
    }

    /// `MoveWindow`: the content goes with the window, and so do its descendants.
    pub(super) fn moved(&mut self, hwnd: u32, x: i32, y: i32) {
        self.at(hwnd).moved = Some((x, y));
        self.relayout();
    }

    /// Recomputes every window's position (parents have the lower ids) and marks what moved.
    fn relayout(&mut self) {
        // The root of the page tree is the lowest-id window that was moved and has no position record (window 28 of the Dell
        // menu: moved to the block origin). Every record of the tree is block-relative: in the 9-menu walk 258 of 258 windows with
        // a known parent sit at the root's position plus their record.
        let origin = self.list.iter().find(|(_, w)| w.moved.is_some() && w.rec.is_none()).and_then(|(_, w)| w.moved);
        for i in 0..self.list.len() {
            let w = &self.list[i].1;
            let pos = match (w.moved, w.rec) {
                (Some(p), _) => p,
                (None, Some((parent, r))) => {
                    let base = self.list[..i].binary_search_by_key(&parent, |p| p.0).ok().map(|j| &self.list[j].1);
                    match base {
                        Some(p) if p.moved.is_some() || p.rec.is_some() => {
                            let pr = p.rec.map_or((0, 0), |(_, q)| (q[0], q[1]));
                            (p.x + r[0] - pr.0, p.y + r[1] - pr.1)
                        }
                        // A parent that was never logged (the Display Info page window 734 is a child of window 347, whose
                        // record is only logged when 347 itself is shown) is a window of the tree: the draws of the page are at
                        // origin plus record exactly (fill 3258,1351,458,632 = 2405 + 853, 1351 + 0). Parent 0 is the screen.
                        None if parent != 0 => origin.map_or((r[0], r[1]), |o| (o.0 + r[0], o.1 + r[1])),
                        _ => (r[0], r[1]),
                    }
                }
                _ => continue,
            };
            let w = &mut self.list[i].1;
            if (w.x, w.y) != pos {
                let old = w.shown.then(|| w.area()).flatten();
                (w.x, w.y) = pos;
                let new = w.shown.then(|| w.area()).flatten();
                for a in old.into_iter().chain(new) {
                    self.touch(a);
                }
            }
        }
    }

    /// Hides every window and blanks the surfaces (the OSD closed; the code paints a window again when it shows it).
    pub(super) fn hide_all(&mut self) {
        for w in &mut self.list {
            w.1.shown = false;
            if let Some(s) = &mut w.1.surf {
                s.clear();
            }
        }
        self.dirty.clear();
    }

    /// The window a draw at `r` (x, y, w, h) belongs to, if any; a window with no record and no size is given the rectangle's size.
    pub(super) fn owner(&mut self, r: (i32, i32, i32, i32)) -> Option<usize> {
        if r.2 <= 0 || r.3 <= 0 {
            return None;
        }
        let shown = |w: &Win| w.shown;
        let exact = (0..self.list.len()).rev().find(|&i| {
            let w = &self.list[i].1;
            shown(w) && w.surf.as_ref().is_some_and(|s| (w.x, w.y, s.w as i32, s.h as i32) == r)
        });
        if exact.is_some() {
            return exact;
        }
        for i in (0..self.list.len()).rev() {
            let w = &mut self.list[i].1;
            if !w.shown {
                continue;
            }
            match &w.surf {
                Some(s) => {
                    let (sw, sh) = (s.w as i32, s.h as i32);
                    let inside = if w.rec.is_some() {
                        r.0 >= w.x && r.1 >= w.y && r.0 + r.2 <= w.x + sw && r.1 + r.3 <= w.y + sh
                    } else {
                        r.0 >= w.x && r.1 >= w.y && r.0 < w.x + sw && r.1 < w.y + sh
                    };
                    if inside {
                        return Some(i);
                    }
                }
                None if w.rec.is_none() && (r.0, r.1) == (w.x, w.y) => {
                    w.surf = Some(Canvas::new(r.2 as usize, r.3 as usize));
                    return Some(i);
                }
                None => {}
            }
        }
        None
    }

    /// The surface of window `i` and its position.
    pub(super) fn surface(&mut self, i: usize) -> Option<(&mut Canvas, i32, i32)> {
        let w = &mut self.list[i].1;
        let (x, y) = (w.x, w.y);
        w.surf.as_mut().map(|s| (s, x, y))
    }

    /// Rebuilds the changed areas of `out` from `base` and the shown windows.
    pub(super) fn compose(&mut self, base: &Canvas, out: &mut Canvas) {
        for a in std::mem::take(&mut self.dirty) {
            let (x0, y0, x1, y1) = (a.0.max(0), a.1.max(0), a.2.min(out.w as i32), a.3.min(out.h as i32));
            if x1 <= x0 || y1 <= y0 {
                continue;
            }
            for y in y0..y1 {
                let (o, n) = (4 * (y as usize * out.w + x0 as usize), 4 * (x1 - x0) as usize);
                out.buf[o..o + n].copy_from_slice(&base.buf[o..o + n]);
            }
            for (_, w) in self.list.iter().filter(|w| w.1.shown) {
                let Some(s) = &w.surf else { continue };
                let (wx0, wy0, wx1, wy1) =
                    (x0.max(w.x), y0.max(w.y), x1.min(w.x + s.w as i32), y1.min(w.y + s.h as i32));
                for y in wy0..wy1 {
                    for x in wx0..wx1 {
                        let i = 4 * ((y - w.y) as usize * s.w + (x - w.x) as usize);
                        if s.buf[i + 3] != 0 {
                            let d = 4 * (y as usize * out.w + x as usize);
                            out.buf[d..d + 4].copy_from_slice(&s.buf[i..i + 4]);
                        }
                    }
                }
            }
            if !self.raw_key {
                for y in y0..y1 {
                    let row =
                        &mut out.buf[4 * (y as usize * out.w + x0 as usize)..4 * (y as usize * out.w + x1 as usize)];
                    for px in row.chunks_exact_mut(4).filter(|p| p[3] != 0 && p[..3] == KEY) {
                        px.fill(0);
                    }
                }
            }
        }
    }
}
