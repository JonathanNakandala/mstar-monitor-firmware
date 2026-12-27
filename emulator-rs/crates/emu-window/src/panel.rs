//! The window: the OSD frame on top and a strip below it with one rectangle per button and a status line. Pure geometry and
//! drawing into a [`Frame`]; the hit test turns a mouse position into a button index.

use crate::frame::Frame;
use crate::glyph;

/// Height of the strip below the OSD frame.
pub const PANEL_H: i32 = 64;
const GAP: i32 = 4;
const BUTTON_H: i32 = 34;
const SCALE: i32 = 2;
const IDLE: u32 = 0x3a_3f_4a;
const HELD: u32 = 0x5b_9b_d5;
const TEXT: u32 = 0xee_ee_ee;
const STRIP: u32 = 0x14_16_1a;

/// Where everything is, for a frame size and a number of buttons.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Layout {
    /// Window width (the frame's).
    pub w: i32,
    /// Window height (frame plus strip).
    pub h: i32,
    frame_h: i32,
    rects: Vec<[i32; 4]>,
}

impl Layout {
    /// Lays out `n` buttons in a row below a `frame_w` x `frame_h` frame (each at most 120 px wide, centred).
    #[must_use]
    pub fn new(frame_w: usize, frame_h: usize, n: usize) -> Self {
        let (w, fh) = (frame_w as i32, frame_h as i32);
        let bw = if n == 0 { 0 } else { ((w - GAP) / n as i32).min(120) };
        let x0 = (w - bw * n as i32) / 2;
        let rects = (0..n as i32).map(|i| [x0 + i * bw + GAP / 2, fh + GAP, (bw - GAP).max(1), BUTTON_H]).collect();
        Self { w, h: fh + PANEL_H, frame_h: fh, rects }
    }

    /// The button under a window pixel.
    #[must_use]
    pub fn hit(&self, x: i32, y: i32) -> Option<usize> {
        self.rects.iter().position(|r| x >= r[0] && x < r[0] + r[2] && y >= r[1] && y < r[1] + r[3])
    }

    /// The rectangle of a button (x, y, w, h).
    #[must_use]
    pub fn rect(&self, i: usize) -> Option<[i32; 4]> {
        self.rects.get(i).copied()
    }

    /// The window frame: `osd` on top, the strip below with the buttons (the held one lit) and the status text.
    #[must_use]
    pub fn draw(&self, osd: &Frame, labels: &[&str], held: Option<usize>, status: &str) -> Frame {
        let mut f = Frame::new(self.w.max(0) as usize, self.h.max(0) as usize, STRIP);
        for (dst, src) in f.px.chunks_exact_mut(self.w.max(1) as usize).zip(osd.px.chunks_exact(osd.w.max(1))) {
            let n = dst.len().min(src.len());
            dst[..n].copy_from_slice(&src[..n]);
        }
        for (i, r) in self.rects.iter().enumerate() {
            f.fill(r[0], r[1], r[2], r[3], if held == Some(i) { HELD } else { IDLE });
            let label = labels.get(i).copied().unwrap_or("");
            let (tw, th) = (glyph::width(label, SCALE), glyph::height(SCALE));
            glyph::draw(&mut f, r[0] + (r[2] - tw) / 2, r[1] + (r[3] - th) / 2, SCALE, TEXT, label);
        }
        glyph::draw(&mut f, GAP, self.frame_h + GAP + BUTTON_H + 8, SCALE, TEXT, status);
        f
    }
}
