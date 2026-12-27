//! Draws a draw log onto an RGBA framebuffer from the OSD resources. The log is what the stock code asked the 2D engine
//! to do; this is a reconstruction from those requests (no GE or GOP model), so what it cannot know it leaves out and
//! counts: see [`Stats`] and `docs/osd.md` for the table of what renders.

mod canvas;
pub mod dump;
mod paint;
mod plane;
mod text;
mod windows;

pub use canvas::{Canvas, q555};
pub use text::TextStyle;

use plane::Plane;

use crate::log::{Draw, Entry};
use crate::map::{DEFAULT_IDLE_UI, OsdMap};
use crate::res::Resources;
use emu_devices::ge::gradient::APPROXIMATE;
use paint::{Painted, paint};
use std::rc::Rc;
use windows::Windows;

/// Primitive kinds seen in the log.
pub const FILL: u32 = 2;
/// Static text (a table record: font, string id, colour).
pub const TEXT_STATIC: u32 = 3;
/// Bitmap (record starts with the bitmap index).
pub const BITMAP: u32 = 4;
/// Level bar parts (track and value fill, 24-byte colour record: `from` ARGB at 0, `to` ARGB at 4, the style at 8, the
/// same as in a [`FILL`]). Plain in every one of the 8 calls of the stock walk. A part with two colours and round corners is
/// not drawn.
pub const RECT: u32 = 5;
/// Dynamic text (the record points at the string).
pub const TEXT_DYNAMIC: u32 = 6;
/// Per primitive kind: calls seen, calls painted, calls skipped on purpose or for lack of data.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Stats {
    /// `(kind, seen, painted)` sorted by kind.
    pub kinds: Vec<(u32, u64, u64)>,
    /// How many of the painted calls were colour gradients: these are approximate.
    pub gradients: u64,
}

impl Stats {
    fn count(&mut self, kind: u32, painted: Painted) {
        self.gradients += u64::from(painted == Painted::Gradient);
        if !self.kinds.iter().any(|k| k.0 == kind) {
            self.kinds.push((kind, 0, 0));
            self.kinds.sort_unstable();
        }
        if let Some(k) = self.kinds.iter_mut().find(|k| k.0 == kind) {
            k.1 += 1;
            k.2 += u64::from(painted != Painted::No);
        }
    }

    /// One line for a report that holds gradients, `None` if there is none.
    #[must_use]
    pub fn gradient_note(&self) -> Option<String> {
        (self.gradients > 0).then(|| format!("gradients: {} painted, {APPROXIMATE}", self.gradients))
    }
}

/// The resources a renderer reads: borrowed, or shared through an `Rc` so a session can own them (switching firmware
/// builds a new renderer without a self-referential borrow).
#[derive(Clone)]
enum Res<'a> {
    Borrowed(&'a Resources),
    Shared(Rc<Resources>),
}

impl Res<'_> {
    fn get(&self) -> &Resources {
        match self {
            Self::Borrowed(r) => r,
            Self::Shared(r) => r,
        }
    }
}

/// The renderer: a framebuffer, the resources and the language.
pub struct Renderer<'a> {
    /// The framebuffer: the base layer with the shown windows over it, rebuilt at the end of every `play`.
    pub canvas: Canvas,
    /// What was painted.
    pub stats: Stats,
    res: Res<'a>,
    lang: usize,
    base: Canvas,
    wins: Windows,
    /// The log has the firmware's copy step: draws go to `base` (its off-screen buffer), `Present` copies to `canvas`.
    presents: bool,
    /// UI states of the closed OSD.
    idle_ui: Vec<u32>,
    /// A map whose pages each draw into their own plane (the Samsung): draws go to `base`, presents to the plane's front.
    plane: Option<Plane>,
}

impl<'a> Renderer<'a> {
    /// A renderer on a `w` x `h` canvas for language `lang` (0 English; 6 uses the second font set).
    #[must_use]
    pub fn new(res: &'a Resources, w: usize, h: usize, lang: usize) -> Self {
        Self {
            canvas: Canvas::new(w, h),
            stats: Stats::default(),
            res: Res::Borrowed(res),
            lang,
            base: Canvas::new(w, h),
            wins: Windows::default(),
            presents: false,
            idle_ui: vec![DEFAULT_IDLE_UI],
            plane: None,
        }
    }

    /// A renderer that owns its resources through an `Rc` (no borrow: it can live as long as its session).
    #[must_use]
    pub fn shared(res: Rc<Resources>, w: usize, h: usize, lang: usize) -> Renderer<'static> {
        Renderer {
            canvas: Canvas::new(w, h),
            stats: Stats::default(),
            res: Res::Shared(res),
            lang,
            base: Canvas::new(w, h),
            wins: Windows::default(),
            presents: false,
            idle_ui: vec![DEFAULT_IDLE_UI],
            plane: None,
        }
    }

    /// Takes the map's closed-OSD states and, if the map hooks the copy step, shows only what the firmware presents. For a
    /// log the hooks of `map` fill; a stored log goes through [`Self::for_log`].
    pub fn for_map(&mut self, map: &OsdMap) {
        self.idle_ui.clone_from(&map.idle_ui);
        self.presents = map.present.is_some();
        self.plane = map.plane.map(|frame| Plane::new(frame, (self.canvas.w, self.canvas.h)));
    }

    /// [`Self::for_map`] for a stored log: one with no `Present` entry is rendered as before (window table, 0x10).
    pub fn for_log(&mut self, map: &OsdMap, entries: &[Entry]) {
        if entries.iter().any(|e| matches!(e, Entry::Present { .. })) {
            self.for_map(map);
        }
    }

    /// Forgets everything painted (a loaded state replays its log from the start).
    pub fn reset(&mut self) {
        let raw = self.wins.raw_key;
        let (w, h) = (self.canvas.w, self.canvas.h);
        *self = Self {
            canvas: Canvas::new(w, h),
            stats: Stats::default(),
            res: self.res.clone(),
            lang: self.lang,
            base: Canvas::new(w, h),
            wins: Windows::default(),
            presents: self.presents,
            idle_ui: std::mem::take(&mut self.idle_ui),
            plane: self.plane.as_ref().map(Plane::blank),
        };
        self.wins.raw_key = raw;
    }

    /// Shows the GOP key colour (0x0420: 8, 8, 0) as an ordinary colour instead of transparent (a debugging view).
    pub fn set_raw_key(&mut self, raw: bool) {
        self.wins.raw_key = raw;
    }

    fn rect(d: &Draw) -> (i32, i32, i32, i32) {
        (d.rect[0], d.rect[1], d.rect[2], d.rect[3])
    }

    fn draw(&mut self, d: &Draw) {
        let r = Self::rect(d);
        if self.presents {
            let painted = paint(&mut self.base, self.res.get(), self.lang, d, r, self.plane.is_some());
            self.stats.count(d.kind, painted);
            return;
        }
        let owner = self.wins.owner(r);
        let area = (r.0, r.1, r.0 + r.2, r.1 + r.3);
        let painted = if let Some((surf, x, y)) = owner.and_then(|i| self.wins.surface(i)) {
            paint(surf, self.res.get(), self.lang, d, (r.0 - x, r.1 - y, r.2, r.3), false)
        } else {
            paint(&mut self.base, self.res.get(), self.lang, d, r, false)
        };
        self.wins.touch(area);
        self.stats.count(d.kind, painted);
    }

    /// Copies the rectangle (x, y, w, h) of the back buffer to the picture, the key colour left transparent.
    fn present(&mut self, r: [i32; 4]) {
        let key = (!self.wins.raw_key).then_some(if self.plane.is_some() { plane::KEY } else { windows::KEY });
        let limit = (self.canvas.w, self.canvas.h);
        if let Some(p) = &mut self.plane {
            p.present(&self.base, r, key);
        } else {
            plane::copy_keyed(&self.base, &mut self.canvas, r, limit, key);
        }
    }

    /// A fill outside the draw primitive: of the off-screen buffer (0, seen only once presented) or of a displayed one.
    fn clear(&mut self, buffer: u32, argb: u32, r: [i32; 4]) {
        let back = buffer == 0;
        let cv = if back { &mut self.base } else { &mut self.canvas };
        let (x0, y0, x1, y1) = cv.clipped(r[0], r[1], r[2], r[3], (0, 0, cv.w as i32, cv.h as i32));
        if x1 <= x0 || y1 <= y0 {
            return;
        }
        let rgb = [q555(argb >> 16), q555(argb >> 8), q555(argb)];
        let seen = argb >> 24 != 0 && (back || self.wins.raw_key || rgb != windows::KEY);
        // with planes only the off-screen buffer is one of this renderer's
        if !back && self.plane.is_some() {
            return;
        }
        let px = if seen { [rgb[0], rgb[1], rgb[2], 255] } else { [0; 4] };
        for y in y0..y1 {
            let a = 4 * (y as usize * cv.w + x0 as usize);
            for p in cv.buf[a..a + 4 * (x1 - x0) as usize].chunks_exact_mut(4) {
                p.copy_from_slice(&px);
            }
        }
    }

    /// True if a marker with this UI state clears the picture (a closed-OSD state).
    #[must_use]
    pub fn closes(&self, ui: Option<u32>) -> bool {
        ui.is_some_and(|u| self.idle_ui.contains(&u))
    }

    /// Plays entries in order (the code draws overlapping windows in turn: a row's background and label, then the dynamic
    /// label over its own background). At every mark `at_mark(label, ui, canvas)` sees the picture; a mark whose UI state
    /// is a closed-OSD state then clears it (not the firmware's off-screen buffer). With the copy step ([`Self::for_map`])
    /// draws go off screen, only `Present` rectangles reach the picture, and the window entries are not used.
    pub fn play(&mut self, entries: &[Entry], at_mark: &mut dyn FnMut(&str, Option<u32>, &Canvas)) {
        for e in entries {
            match e {
                Entry::Draw(d) => self.draw(d),
                Entry::Present { rect, .. } if self.presents => self.present(*rect),
                Entry::Geom { hwnd: 0, rect, .. } if self.plane.is_some() => self.page(*rect),
                Entry::Clear { buffer, argb, rect, .. } if self.presents => self.clear(*buffer, *argb, *rect),
                Entry::Show { .. } | Entry::Geom { .. } | Entry::Move { .. } if self.presents => {}
                Entry::Present { .. } | Entry::Clear { .. } | Entry::Cell { .. } => {}
                Entry::Show { hwnd, on, last, .. } => self.wins.show(*hwnd, *on != 0, *last),
                Entry::Geom { hwnd, parent, rect } => self.wins.geom(*hwnd, *parent, *rect),
                Entry::Move { hwnd, x, y, .. } => self.wins.moved(*hwnd, *x, *y),
                Entry::Mark { label, ui, .. } => {
                    self.compose();
                    at_mark(label, *ui, &self.canvas);
                    if self.closes(*ui) {
                        self.canvas.clear();
                        if let Some(p) = &mut self.plane {
                            p.clear();
                        }
                        if !self.presents {
                            self.base.clear();
                        }
                        self.wins.hide_all();
                    }
                }
            }
        }
        self.compose();
    }

    /// The root window of a page: another size means another plane, so what was drawn is gone.
    fn page(&mut self, r: [i32; 4]) {
        if self.plane.as_mut().is_some_and(|p| p.resize((r[2], r[3]))) {
            self.base.clear();
            self.canvas.clear();
        }
    }

    fn compose(&mut self) {
        match &mut self.plane {
            Some(p) => p.compose(&mut self.canvas),
            None => self.wins.compose(&self.base, &mut self.canvas),
        }
    }
}
