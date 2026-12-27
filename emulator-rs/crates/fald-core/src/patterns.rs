//! Test pictures (`patterns.py`): boxes, windows, the subtitle and star stills. Panel codes, not HDR signal.

use crate::frame::Frame;
use crate::params::{SCREEN_H, SCREEN_W};
use crate::rng::Rng;

/// Off-grid centre x (zone 12, +80).
pub const CX: i64 = 12 * 160 + 80;
/// Off-grid centre y (zone 8, +65).
pub const CY: i64 = 8 * 135 + 65;

/// A black-on-`level` picture: every pixel `level`.
#[must_use]
pub fn blank(level: u8) -> Frame {
    Frame::blank(level)
}

/// A white rectangle (`value`) of `w` x `h` centred on (`cx`, `cy`) over `back`.
#[must_use]
pub fn boxed(cx: i64, cy: i64, w: i64, h: i64, value: u8, back: u8) -> Frame {
    Frame::boxed(cx, cy, w, h, value, back)
}

/// A centred white window covering `percent` of the area.
#[must_use]
pub fn window(percent: f64) -> Frame {
    let side = (percent / 100.0).sqrt();
    let w = (SCREEN_W as f64 * side).round_ties_even() as i64;
    let h = (SCREEN_H as f64 * side).round_ties_even() as i64;
    boxed(SCREEN_W as i64 / 2, SCREEN_H as i64 / 2, w, h, 255, 0)
}

/// Two lines of blocky glyph strokes near the bottom.
#[must_use]
pub fn subtitle(value: u8, back: u8) -> Frame {
    let mut f = blank(back);
    let mut rng = Rng::new(1);
    for (y, x0, x1) in [(1840_i64, 1100_i64, 2740_i64), (1940, 1350, 2490)] {
        for x in (x0..x1).step_by(40) {
            if rng.random() < 0.15 {
                continue;
            }
            f.fill(x, x + 10, y, y + 60, value);
            let top = y + rng.integers(0, 50);
            f.fill(x, x + 30, top, top + 10, value);
        }
    }
    f
}

/// 300 small stars on black.
#[must_use]
pub fn starfield() -> Frame {
    let mut f = blank(0);
    let mut rng = Rng::new(2);
    let xs = rng.integers_vec(0, SCREEN_W as i64 - 4, 300);
    let ys = rng.integers_vec(0, SCREEN_H as i64 - 4, 300);
    let vs = rng.integers_vec(120, 256, 300);
    for ((x, y), v) in xs.into_iter().zip(ys).zip(vs) {
        f.fill(x, x + 4, y, y + 4, v as u8);
    }
    f
}

/// The names of `patterns.STILLS`.
pub const STILL_NAMES: [&str; 8] =
    ["dot20", "dot100", "window1", "window10", "subtitle", "subtitle_dark", "starfield", "midgrey_spot"];

/// One of `patterns.STILLS` by name.
#[must_use]
pub fn still(name: &str) -> Option<Frame> {
    Some(match name {
        "dot20" => boxed(CX, CY, 20, 20, 255, 0),
        "dot100" => boxed(CX, CY, 100, 100, 255, 0),
        "window1" => window(1.0),
        "window10" => window(10.0),
        "subtitle" => subtitle(255, 0),
        "subtitle_dark" => subtitle(255, 40),
        "starfield" => starfield(),
        "midgrey_spot" => boxed(CX, CY, 200, 200, 255, 50),
        _ => return None,
    })
}
