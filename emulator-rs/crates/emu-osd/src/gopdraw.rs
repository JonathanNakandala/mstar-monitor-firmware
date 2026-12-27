//! Draws the second-family log: at every marker the page of the UI state is drawn as text in the window the firmware set.
//!
//! Spacing: a glyph is its ink width (12 minus the two bearings), plus a pixel before it unless its header word has bit 15 set [I, from the
//! composing code]. Inferred, not read from the hardware: the page's strings go to the page's text items in item order (the firmware maps an item to
//! a string through per-language tile tables this does not decode); a 12 x 18 glyph cell is zoomed by an integer factor of the map
//! (`text_source.zoom`); the window background, the focus bar and the text colour are placeholders (no palette or icon is decoded).

use crate::glyphcell::Glyphs;
use crate::gop::GopEvent;
use crate::map::OsdMap;
use crate::render::Canvas;
use crate::textsrc::TextSource;

/// Placeholder colours (the palette blobs are not decoded).
const BACKGROUND: [u8; 3] = [24, 26, 32];
const FOCUS_BAR: [u8; 3] = [38, 86, 160];
const INK: [u8; 3] = [235, 235, 235];

/// One picture, at a marker.
pub struct Frame {
    /// The marker's label.
    pub label: String,
    /// The marker's UI state byte.
    pub ui: Option<u32>,
    /// The picture.
    pub canvas: Canvas,
    /// Strings drawn.
    pub drawn: usize,
    /// Strings the page has in this language (the rest have no item to go to).
    pub total: usize,
}

type Item = (u32, u32, u32, bool);

fn area(r: &[i32; 4]) -> i64 {
    i64::from((r[1] - r[0]).max(0)) * i64::from((r[3] - r[2]).max(0))
}

/// One glyph run at pixel `(x, y)`; returns the x after it.
fn draw_text(cv: &mut Canvas, t: &TextSource, ids: &[u16], at: (i32, i32), z: i32, clip: (i32, i32, i32, i32)) -> i32 {
    let mut x = at.0;
    for (n, g) in ids.iter().filter_map(|&i| t.glyph(i)).enumerate() {
        // the composing code (0x263e24 on the KTC) adds one pixel before a glyph whose header word is not negative
        if n > 0 && g.header & 0x8000 == 0 {
            x += z;
        }
        let (l, _) = g.bearings();
        let adv = Glyphs::advance(&g);
        for (r, row) in g.rows.iter().enumerate() {
            for c in usize::from(l)..usize::from(l) + adv {
                if row >> (11 - c) & 1 == 1 {
                    let (px, py) = (x + (c - usize::from(l)) as i32 * z, at.1 + r as i32 * z);
                    cv.fill((px, py, z, z), INK, clip);
                }
            }
        }
        x += adv as i32 * z;
    }
    x
}

/// What one marker shows: the page of the UI state, its text items, the focus and the window the firmware set.
#[derive(Clone, Debug)]
pub struct Page {
    /// The marker's label.
    pub label: String,
    /// The marker's UI state byte.
    pub ui: Option<u32>,
    /// The focus byte at the marker.
    pub focus: Option<u32>,
    items: Vec<Item>,
    win: Option<[i32; 4]>,
}

/// The state the log is played with, one event at a time (the live window feeds it as the firmware runs).
#[derive(Debug, Default)]
pub struct Player {
    wins: Vec<[i32; 4]>,
    items: Vec<Item>,
    win: Option<[i32; 4]>,
    page: Vec<Item>,
    page_ui: Option<u32>,
}

impl Player {
    /// Takes one event; a marker returns the [`Page`] to draw.
    pub fn feed(&mut self, e: &GopEvent) -> Option<Page> {
        match e {
            GopEvent::Win { ltrb, .. } => self.wins.push(*ltrb),
            GopEvent::Item { index, col, row, text } => self.items.push((*index, *col, *row, *text)),
            GopEvent::Mark { label, ui, focus } => {
                if !self.items.is_empty() || ui != &self.page_ui {
                    self.page = std::mem::take(&mut self.items);
                    self.page.sort_by_key(|i| i.0);
                    self.page.dedup_by_key(|i| i.0);
                }
                self.page_ui = *ui;
                if let Some(best) = self.wins.drain(..).max_by_key(area) {
                    self.win = Some(best);
                }
                return Some(Page {
                    label: label.clone(),
                    ui: *ui,
                    focus: *focus,
                    items: self.page.clone(),
                    win: self.win,
                });
            }
        }
        None
    }
}

/// Draws a page onto `canvas` (which must be clear); returns the strings drawn and the strings the page has.
pub fn draw_page(p: &Page, map: &OsdMap, text: &TextSource, lang: usize, canvas: &mut Canvas) -> (usize, usize) {
    let z = text.spec.zoom as i32;
    let idle = map.gop.and_then(|g| g.idle_ui);
    let strings = p.ui.filter(|u| Some(*u) != idle).and_then(|u| text.page_strings(u, lang));
    let (mut drawn, mut total) = (0, 0);
    if let (Some(strings), Some(r)) = (strings, p.win) {
        let clip = (r[0], r[2], r[1], r[3]);
        canvas.fill((r[0], r[2], r[1] - r[0], r[3] - r[2]), BACKGROUND, clip);
        total = strings.len();
        for (k, it) in p.items.iter().filter(|i| i.3).enumerate() {
            let Some(ids) = strings.get(k) else { break };
            let (x, y) = (r[0] + it.1 as i32 * 12 * z, r[2] + it.2 as i32 * 18 * z);
            if p.focus == Some(it.0) {
                canvas.fill((r[0], y, r[1] - r[0], 18 * z), FOCUS_BAR, clip);
            }
            draw_text(canvas, text, ids, (x, y), z, clip);
            drawn += 1;
        }
    }
    (drawn, total)
}

/// Plays the log; one frame per marker.
#[must_use]
pub fn render(events: &[GopEvent], map: &OsdMap, text: &TextSource, lang: usize) -> Vec<Frame> {
    let (w, h) = (map.canvas.0 as usize, map.canvas.1 as usize);
    let mut player = Player::default();
    let mut out = vec![];
    for page in events.iter().filter_map(|e| player.feed(e)) {
        let mut canvas = Canvas::new(w, h);
        let (drawn, total) = draw_page(&page, map, text, lang, &mut canvas);
        out.push(Frame { label: page.label, ui: page.ui, canvas, drawn, total });
    }
    out
}
