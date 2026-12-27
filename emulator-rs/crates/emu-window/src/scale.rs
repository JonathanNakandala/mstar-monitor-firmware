//! How the frame is scaled into the window: whole-number zoom (1x, 2x, 3x ... in logical points, so a Retina screen
//! gets the same size with more pixels), or fit to the window with the aspect kept; nearest neighbour by default, optionally
//! smooth (bilinear). One [`Placement`] serves both the picture and the mouse, so a click lands where it is drawn at every
//! scale. Pure functions over pixels: no window library.

// pixel arithmetic on window-sized numbers (a few thousand at most): the casts are exact
#![allow(
    clippy::cast_precision_loss,
    clippy::cast_possible_truncation,
    clippy::cast_sign_loss,
    clippy::cast_possible_wrap
)]

use crate::frame::Frame;

/// The largest whole-number zoom.
pub const MAX_ZOOM: u8 = 8;

/// Fixed whole-number zoom or fit.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ScaleMode {
    /// This many logical points per frame pixel.
    Zoom(u8),
    /// As large as the window allows with the aspect kept.
    Fit,
}

/// The scale choice, shown in the View menu.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ViewScale {
    /// Zoom or fit.
    pub mode: ScaleMode,
    /// Bilinear instead of nearest neighbour.
    pub smooth: bool,
}

impl Default for ViewScale {
    fn default() -> Self {
        Self { mode: ScaleMode::Zoom(1), smooth: false }
    }
}

impl ViewScale {
    /// One zoom step up or down (from fit: to 1x first).
    #[must_use]
    pub fn step(self, up: bool) -> Self {
        let n = match self.mode {
            ScaleMode::Zoom(n) if up => (n + 1).min(MAX_ZOOM),
            ScaleMode::Zoom(n) => n.saturating_sub(1).max(1),
            ScaleMode::Fit => 1,
        };
        Self { mode: ScaleMode::Zoom(n), ..self }
    }

    /// The window size this asks for (physical pixels) for a frame and the display's scale factor; `None` for fit (the
    /// window decides).
    #[must_use]
    pub fn wanted_size(self, frame: (usize, usize), dpi: f64) -> Option<(u32, u32)> {
        let ScaleMode::Zoom(n) = self.mode else { return None };
        let p = f64::from(n) * dpi;
        Some(((frame.0 as f64 * p).round() as u32, (frame.1 as f64 * p).round() as u32))
    }
}

/// Where the frame sits in the window, in physical pixels.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Placement {
    /// Physical pixels per frame pixel.
    pub ppx: f64,
    /// Left edge of the frame in the window (negative if the window is smaller).
    pub off_x: i32,
    /// Top edge.
    pub off_y: i32,
    /// Drawn size.
    pub dest: (u32, u32),
}

impl Placement {
    /// For a window of `win` physical pixels showing a `frame`, with display scale factor `dpi`.
    #[must_use]
    pub fn new(v: ViewScale, win: (u32, u32), frame: (usize, usize), dpi: f64) -> Self {
        let (fw, fh) = (frame.0.max(1) as f64, frame.1.max(1) as f64);
        let ppx = match v.mode {
            ScaleMode::Zoom(n) => f64::from(n) * dpi.max(0.1),
            ScaleMode::Fit => (f64::from(win.0) / fw).min(f64::from(win.1) / fh).max(0.1),
        };
        let dest = ((fw * ppx).round() as u32, (fh * ppx).round() as u32);
        let centre = |w: u32, d: u32| (i64::from(w) - i64::from(d)).div_euclid(2) as i32;
        Self { ppx, off_x: centre(win.0, dest.0), off_y: centre(win.1, dest.1), dest }
    }

    /// The frame pixel under a window position (physical pixels, as winit reports them).
    #[must_use]
    pub fn to_frame(&self, x: f64, y: f64) -> (i32, i32) {
        let c = |v: f64, off: i32| ((v - f64::from(off)) / self.ppx).floor().clamp(-1e6, 1e6) as i32;
        (c(x, self.off_x), c(y, self.off_y))
    }
}

fn source(d: usize, off: i32, ppx: f64, n: usize) -> Option<usize> {
    let s = ((d as f64 + 0.5 - f64::from(off)) / ppx).floor();
    (s >= 0.0 && (s as usize) < n).then_some(s as usize)
}

fn blend(a: u32, b: u32, t: f32) -> u32 {
    let ch = |s: u32| {
        let (x, y) = (((a >> s) & 0xff) as f32, ((b >> s) & 0xff) as f32);
        ((x + (y - x) * t).round() as u32) << s
    };
    ch(16) | ch(8) | ch(0)
}

fn bilinear(f: &Frame, x: f64, y: f64) -> u32 {
    let (fx, fy) = ((x - 0.5).clamp(0.0, (f.w - 1) as f64), (y - 0.5).clamp(0.0, (f.h - 1) as f64));
    let (x0, y0) = (fx.floor() as usize, fy.floor() as usize);
    let (x1, y1) = ((x0 + 1).min(f.w - 1), (y0 + 1).min(f.h - 1));
    let (tx, ty) = ((fx - x0 as f64) as f32, (fy - y0 as f64) as f32);
    let at = |x: usize, y: usize| f.px[y * f.w + x];
    blend(blend(at(x0, y0), at(x1, y0), tx), blend(at(x0, y1), at(x1, y1), tx), ty)
}

/// Draws `f` at `p` into `out` (`out_w` by `out_h` words, 0x00RRGGBB); the rest of the window is black.
pub fn render(f: &Frame, p: &Placement, smooth: bool, out: &mut [u32], out_w: usize, out_h: usize) {
    out.fill(0);
    if f.w == 0 || f.h == 0 || out_w == 0 || f.px.len() < f.w * f.h {
        return;
    }
    let xs: Vec<Option<usize>> = (0..out_w).map(|d| source(d, p.off_x, p.ppx, f.w)).collect();
    let smooth = smooth && (p.ppx - 1.0).abs() > 1e-9;
    // Nearest only: the source row and output row drawn last, so that a repeated row is copied, not rebuilt.
    let mut drawn: Option<(usize, usize)> = None;
    for dy in 0..out_h.min(out.len() / out_w) {
        let Some(sy) = source(dy, p.off_y, p.ppx, f.h) else { continue };
        if let Some((_, from)) = drawn.filter(|&(last, _)| last == sy && !smooth) {
            out.copy_within(from * out_w..(from + 1) * out_w, dy * out_w);
            continue;
        }
        drawn = Some((sy, dy));
        for (dx, px) in out[dy * out_w..(dy + 1) * out_w].iter_mut().enumerate() {
            if xs[dx].is_none() {
                continue;
            }
            *px = if smooth {
                bilinear(
                    f,
                    (dx as f64 + 0.5 - f64::from(p.off_x)) / p.ppx,
                    (dy as f64 + 0.5 - f64::from(p.off_y)) / p.ppx,
                )
            } else {
                f.px[sy * f.w + xs[dx].unwrap_or(0)]
            };
        }
    }
}
