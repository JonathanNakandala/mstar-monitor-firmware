//! The OSD capture of a session: the hooks of the board's OSD map (the draw primitive family, or the geometry and focus
//! family of the KTC and GP27U), the log they fill, and the picture rendered from it. Same rules as `emu keys --osd-*`: the
//! renderer opens only the partitions of the board's allow-list; the picture holds vendor art, so it is written only below
//! the scratch directory, which must be a git-ignored or temp folder.

use crate::cellcap::CellLog;
use crate::proto::Failure;
use emu_machine::Machine;
use emu_osd::gop::{self, GopEvent, GopLog};
use emu_osd::log::{Entry, OsdLog};
use emu_osd::render::{Canvas, Renderer, dump};
use emu_osd::res::Resources;
use emu_osd::textsrc::TextSource;
use emu_osd::{OsdMap, hook};
use emu_window::side::osd_map;
use std::path::Path;
use std::rc::Rc;

enum Kind {
    Draw(OsdLog),
    Gop(GopLog, TextSource),
    Cell(Box<CellLog>),
}

/// The hooks, the log and the resources of the renderer.
pub struct Capture {
    kind: Kind,
    map: Option<OsdMap>,
    res: Option<Rc<Resources>>,
    live: Option<Live>,
}

/// The draw family's renderer, kept between pictures so that each one plays only the records logged since the last (the
/// records are append-only; [`Capture::truncate`] drops it).
struct Live {
    r: Renderer<'static>,
    played: usize,
    lang: usize,
    /// Digest and box of the picture at `played` records, keyed by "the UI state is a closed-OSD state".
    digest: Option<(bool, String, Option<Bounds>)>,
}

/// `(x0, y0, x1, y1)`: the smallest rectangle around everything drawn, without its last column and row.
type Bounds = (usize, usize, usize, usize);

/// What a rendered picture is.
pub struct Picture {
    /// SHA-256 of the RGBA pixels.
    pub digest: String,
    /// Width and height.
    pub size: (usize, usize),
    /// The part of the screen that the PNG shows, `(x0, y0, x1, y1)`; `None` if nothing is drawn (the PNG is one empty
    /// pixel then).
    pub drawn: Option<(usize, usize, usize, usize)>,
    /// Colour gradients painted so far: these parts are approximate.
    pub gradients: u64,
}

fn fail(e: impl std::fmt::Display) -> Failure {
    Failure::new("emulator", e.to_string())
}

impl Capture {
    /// Installs the hooks of the board's OSD map; `None` for a board that has no map.
    ///
    /// # Errors
    /// A hook that cannot be installed, or a text source that cannot be read.
    pub fn install(m: &mut Machine) -> Result<Option<Self>, Failure> {
        let Some(map) = osd_map(m.board()).map_err(Failure::bad)? else { return Ok(None) };
        if let Some(spec) = map.gop.and(map.text_source.clone()) {
            let text = TextSource::load(m, spec).map_err(fail)?;
            let log = gop::install(m, &map).map_err(fail)?;
            return Ok(Some(Self { kind: Kind::Gop(log, text), map: Some(map), res: None, live: None }));
        }
        let log = hook::install(m, &map).map_err(fail)?;
        Ok(Some(Self { kind: Kind::Draw(log), map: Some(map), res: None, live: None }))
    }

    /// The engine-only capture, from the stores of a boot with [`emu_osd::cell::watch`] on.
    pub(crate) fn cell(boot: Vec<(u16, u8)>) -> Self {
        Self { kind: Kind::Cell(Box::new(CellLog::new(boot))), map: None, res: None, live: None }
    }

    /// Takes the engine stores made since the last call; false for the other families, which keep their own logs.
    pub(crate) fn absorb(&mut self, m: &mut Machine) -> bool {
        let Kind::Cell(c) = &mut self.kind else { return false };
        c.absorb(m);
        true
    }

    /// True for the engine-only family.
    pub(crate) fn is_cell(&self) -> bool {
        matches!(self.kind, Kind::Cell(_))
    }

    /// The map (state byte addresses), if the board has one.
    #[must_use]
    pub fn map(&self) -> Option<&OsdMap> {
        self.map.as_ref()
    }

    /// `draw-primitive`, `geometry-and-focus` or `osd-engine`.
    #[must_use]
    pub fn family(&self) -> &'static str {
        match self.kind {
            Kind::Draw(_) => "draw-primitive",
            Kind::Gop(..) => "geometry-and-focus",
            Kind::Cell(_) => "osd-engine",
        }
    }

    /// Records so far.
    #[must_use]
    pub fn len(&self) -> usize {
        match &self.kind {
            Kind::Draw(l) => l.len(),
            Kind::Gop(l, _) => l.len(),
            Kind::Cell(c) => c.len(),
        }
    }

    /// True if nothing was recorded.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Forgets the records after the first `n` (a state was restored).
    pub fn truncate(&mut self, n: usize) {
        if self.live.as_ref().is_some_and(|l| l.played > n) {
            self.live = None;
        }
        match &mut self.kind {
            Kind::Draw(l) => l.truncate(n),
            Kind::Gop(l, _) => l.truncate(n),
            Kind::Cell(c) => c.truncate(n),
        }
    }

    fn mark_entry(label: &str, tick: u32, ui: Option<u32>) -> Entry {
        Entry::Mark { label: label.to_owned(), tick, ui }
    }

    /// Puts a marker in the log.
    pub fn mark(&self, label: &str, tick: u32, ui: Option<u32>, focus: Option<u32>) {
        match &self.kind {
            Kind::Draw(l) => l.push(Self::mark_entry(label, tick, ui)),
            Kind::Gop(l, _) => l.push(GopEvent::Mark { label: label.to_owned(), ui, focus: focus.map(|f| f & 0xff) }),
            Kind::Cell(_) => {}
        }
    }

    /// Draw calls logged (the draw family; 0 for the other).
    #[must_use]
    pub fn draws(&self) -> usize {
        match &self.kind {
            Kind::Draw(l) => l.entries().iter().filter(|e| matches!(e, Entry::Draw(_))).count(),
            Kind::Gop(..) | Kind::Cell(_) => 0,
        }
    }

    /// Renders the picture the log gives now (a marker is added to a copy, not to the log), and writes the PNG to `png`
    /// if a path is given. The resources come from `flash` in memory, through the board's allow-list.
    ///
    /// # Errors
    /// No resources for the board, or no picture yet, or the file cannot be written.
    pub fn picture(
        &mut self,
        flash: &[u8],
        at: (u32, Option<u32>, Option<u32>),
        lang: usize,
        png: Option<&Path>,
    ) -> Result<Picture, Failure> {
        let (_, ui, focus) = at;
        let canvas = match &mut self.kind {
            Kind::Draw(_) => return self.draw_picture(flash, ui, lang, png),
            Kind::Gop(log, text) => {
                let mut events = log.events();
                events.push(GopEvent::Mark { label: "serve".into(), ui, focus: focus.map(|f| f & 0xff) });
                let map = self.map.as_ref().ok_or_else(|| fail("no map"))?;
                let frames = emu_osd::gopdraw::render(&events, map, text, lang);
                frames.into_iter().last().ok_or_else(|| fail("no frame yet"))?.canvas
            }
            Kind::Cell(c) => c.picture(),
        };
        let drawn = canvas.bounds();
        write_png(&canvas, drawn, png)?;
        Ok(Picture { digest: dump::digest(&canvas), size: (canvas.w, canvas.h), drawn, gradients: 0 })
    }

    /// The draw family: what playing the whole log and then a marker with `ui` would show.
    fn draw_picture(
        &mut self,
        flash: &[u8],
        ui: Option<u32>,
        lang: usize,
        png: Option<&Path>,
    ) -> Result<Picture, Failure> {
        let Kind::Draw(log) = &self.kind else { return Err(fail("not a draw log")) };
        let map = self.map.as_ref().ok_or_else(|| fail("no map"))?;
        if self.res.is_none() {
            self.res = Some(Rc::new(Resources::from_flash_for(flash, map.partitions).map_err(fail)?));
        }
        let res = self.res.as_ref().ok_or_else(|| fail("no resources"))?;
        let (w, h) = (map.canvas.0 as usize, map.canvas.1 as usize);
        let kept = self.live.take().filter(|l| l.lang == lang && l.played <= log.len());
        let mut live = kept.unwrap_or_else(|| {
            let mut r = Renderer::shared(Rc::clone(res), w, h, lang);
            r.for_map(map);
            Live { r, played: 0, lang, digest: None }
        });
        let new = log.since(live.played);
        if !new.is_empty() {
            live.r.play(&new, &mut |_, _, _| {});
            live.played += new.len();
            live.digest = None;
        }
        // A marker in a closed-OSD state clears the picture; it is not logged, so the renderer is left as it is.
        let closed = live.r.closes(ui);
        let blank;
        let canvas = if closed {
            blank = Canvas::new(w, h);
            &blank
        } else {
            &live.r.canvas
        };
        let (digest, drawn) = match &live.digest {
            Some((was_closed, digest, drawn)) if *was_closed == closed => (digest.clone(), *drawn),
            _ => (dump::digest(canvas), canvas.bounds()),
        };
        write_png(canvas, drawn, png)?;
        let size = (canvas.w, canvas.h);
        live.digest = Some((closed, digest.clone(), drawn));
        let gradients = live.r.stats.gradients;
        self.live = Some(live);
        Ok(Picture { digest, size, drawn, gradients })
    }
}

fn write_png(canvas: &Canvas, drawn: Option<Bounds>, png: Option<&Path>) -> Result<(), Failure> {
    match png {
        Some(path) => {
            std::fs::write(path, dump::canvas_png(canvas, drawn)).map_err(|e| Failure::new("io", e.to_string()))
        }
        None => Ok(()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Width and height in the header of a PNG.
    fn size_of(png: &[u8]) -> (u32, u32) {
        let word = |at: usize| u32::from_be_bytes(png[at..at + 4].try_into().unwrap());
        (word(16), word(20))
    }

    #[test]
    fn the_file_holds_exactly_the_box() {
        let mut canvas = Canvas::new(100, 50);
        assert_eq!((canvas.bounds(), size_of(&dump::canvas_png(&canvas, None))), (None, (1, 1)));
        canvas.fill((30, 7, 42, 13), [1, 2, 3], (0, 0, 100, 50));
        let drawn = canvas.bounds();
        assert_eq!((drawn, size_of(&dump::canvas_png(&canvas, drawn))), (Some((30, 7, 72, 20)), (42, 13)));
    }
}
