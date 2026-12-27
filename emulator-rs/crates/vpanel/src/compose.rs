//! The output picture: one row per firmware variant (input, simulated screen, halo view, zone duty) and the
//! provenance footer, drawn into the window crate's pixel frame so that the live window and the exports are the same.

use emu_window::frame::Frame;
use emu_window::glyph;
use fald_core::Grid;
use fald_core::params::{ZONES_X, ZONES_Y};
use fald_sim::optics::{H, W};

/// Code 255 of the halo view, cd/m2.
pub const HALO_WHITE: f32 = 2.0;
const TEXT: i32 = 2;
const LINE: usize = 14;
const GAP: usize = 4;
const GREY: u32 = 0x00C0_C0C0;
const DIM: u32 = 0x0080_8080;

/// What one variant shows.
pub struct Row<'a> {
    /// "STOCK" or "PATCHED ...".
    pub name: &'a str,
    /// Numbers of this update.
    pub numbers: String,
    /// Screen luminance per plane (cd/m2, 768x432).
    pub screen: &'a [Vec<f32>],
    /// Zone duty, 0..1600.
    pub duty: &'a Grid,
}

/// Canvas layout.
#[derive(Clone, Copy, Debug)]
pub struct Layout {
    /// Simulation cells per canvas pixel: 1 (768x432 views) or 2 (384x216).
    pub shrink: usize,
    /// Code 255 of the screen view, cd/m2.
    pub white: f32,
}

impl Layout {
    fn view(&self) -> (usize, usize) {
        (W / self.shrink, H / self.shrink)
    }

    /// Canvas size for `rows` variants and `footer` lines.
    #[must_use]
    pub fn size(&self, rows: usize, footer: usize) -> (usize, usize) {
        let (vw, vh) = self.view();
        (vw * 4 + GAP * 3, rows * (vh + 2 * LINE + GAP) + footer * LINE + LINE + GAP)
    }

    /// Characters that fit in one footer line.
    #[must_use]
    pub fn columns(&self) -> usize {
        self.size(1, 0).0 / (4 * TEXT as usize)
    }
}

fn text(f: &mut Frame, x: usize, y: usize, colour: u32, s: &str) {
    glyph::draw(f, x as i32 + 2, y as i32 + 2, TEXT, colour, s);
}

/// Puts planes (grey or RGB) at `(x, y)`, mapping each cell mean through `code`.
fn picture(f: &mut Frame, (x, y): (usize, usize), shrink: usize, planes: &[Vec<f32>], code: impl Fn(f32) -> u8) {
    let n = (shrink * shrink) as f32;
    for oy in 0..H / shrink {
        for ox in 0..W / shrink {
            let mean = |p: &Vec<f32>| {
                let mut sum = 0.0;
                for dy in 0..shrink {
                    let at = (oy * shrink + dy) * W + ox * shrink;
                    sum += p.get(at..at + shrink).map_or(0.0, |s| s.iter().sum());
                }
                u32::from(code(sum / n))
            };
            let colour = match planes {
                [r, g, b] => (mean(r) << 16) | (mean(g) << 8) | mean(b),
                _ => planes.first().map_or(0, mean) * 0x0001_0101,
            };
            if let Some(px) = f.px.get_mut((y + oy) * f.w + x + ox) {
                *px = colour;
            }
        }
    }
}

fn encode(lum: f32, white: f32) -> u8 {
    ((lum / white).clamp(0.0, 1.0).powf(1.0 / 2.2) * 255.0 + 0.5) as u8
}

fn zones(f: &mut Frame, (x, y): (usize, usize), (vw, vh): (usize, usize), duty: &Grid) {
    for zy in 0..ZONES_Y {
        for zx in 0..ZONES_X {
            let v = (duty.at(zx, zy).clamp(0, 1600) * 255 / 1600) as u32;
            let (x0, x1) = (zx * vw / ZONES_X, (zx + 1) * vw / ZONES_X);
            let (y0, y1) = (zy * vh / ZONES_Y, (zy + 1) * vh / ZONES_Y);
            f.fill((x + x0) as i32, (y + y0) as i32, (x1 - x0) as i32, (y1 - y0) as i32, 0x0018_1830);
            f.fill((x + x0) as i32, (y + y0) as i32, (x1 - x0 - 1) as i32, (y1 - y0 - 1) as i32, v * 0x0001_0101);
        }
    }
}

/// The canvas of one update. `input` is the source's mean code (0..1) per plane.
#[must_use]
pub fn compose(layout: Layout, input: &[Vec<f32>], rows: &[Row<'_>], footer: &[String]) -> Frame {
    let (width, height) = layout.size(rows.len(), footer.len());
    let mut f = Frame::new(width, height, 0x0010_1018);
    let (vw, vh) = layout.view();
    let column = |i: usize| i * (vw + GAP);
    let mut y = 0;
    for row in rows {
        let titles = [
            format!("{}: INPUT CODES", row.name),
            format!("SIMULATED SCREEN (WHITE={:.0} NIT)", layout.white),
            format!("HALO VIEW (WHITE={HALO_WHITE:.0} NIT)"),
            "LED ZONE DUTY 24X16".to_string(),
        ];
        for (i, t) in titles.iter().enumerate() {
            text(&mut f, column(i), y, GREY, t);
        }
        let top = y + LINE;
        picture(&mut f, (column(0), top), layout.shrink, input, |v| (v * 255.0 + 0.5) as u8);
        picture(&mut f, (column(1), top), layout.shrink, row.screen, |l| encode(l, layout.white));
        picture(&mut f, (column(2), top), layout.shrink, row.screen, |l| encode(l, HALO_WHITE));
        zones(&mut f, (column(3), top), (vw, vh), row.duty);
        text(&mut f, 0, top + vh, GREY, &row.numbers);
        y = top + vh + LINE + GAP;
    }
    for (i, line) in footer.iter().enumerate() {
        text(&mut f, 0, y + i * LINE, DIM, line);
    }
    f
}
