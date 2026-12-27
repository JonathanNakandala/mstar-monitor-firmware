//! Numbers from simulated luminance (`metrics.py`: `Frame`, `render`, `still_metrics`): the picture-dependent
//! masks, the chessboard distance to the nearest lit pixel, and the still-picture metrics.

use std::cell::OnceCell;

use fald_core::Frame;
use fald_core::Grid;
use fald_core::metrics::HALO_THRESHOLD;
use fald_core::params::{PWM_FULL, SCREEN_W};

use crate::optics::{Comp, H, Optics, SCALE, W, backlight, compensate, shrink_lut};

/// SMPTE ST 2084 code on a 10-bit scale in `f32`, operation for operation as numpy evaluates `metrics.pq` on a
/// float32 luminance picture. Its rounding differs from the exact value (`fald_core::metrics::pq`) by about 1e-3
/// relative in the mean error, so the metrics that Python computes on float32 pictures use this one.
#[must_use]
pub fn pq_f32(nits: f32) -> f32 {
    let (m1, m2) = ((2610.0_f64 / 16384.0) as f32, (2523.0_f64 / 4096.0 * 128.0) as f32);
    let (c1, c2, c3) =
        ((3424.0_f64 / 4096.0) as f32, (2413.0_f64 / 4096.0 * 32.0) as f32, (2392.0_f64 / 4096.0 * 32.0) as f32);
    let y = (nits.clamp(0.0, 10000.0) / 10000.0).powf(m1);
    1023.0 * ((c1 + c2 * y) / (1.0 + c3 * y)).powf(m2)
}

/// A picture and everything derived from it that no dimming setting changes.
#[derive(Debug)]
pub struct LumFrame {
    frame: Frame,
    black: Vec<bool>,
    top: Vec<bool>,
    distance: OnceCell<Vec<usize>>,
}

/// Number of panel pixels per simulation pixel for which `pred` holds, as a per-pixel count.
fn counts(codes: &[u8], pred: impl Fn(u8) -> bool) -> Vec<u8> {
    let mut out = vec![0_u8; W * H];
    for (sy, orow) in out.chunks_mut(W).enumerate() {
        for dy in 0..SCALE {
            let start = (sy * SCALE + dy) * SCREEN_W;
            let Some(row) = codes.get(start..start + SCREEN_W) else { continue };
            for (o, cells) in orow.iter_mut().zip(row.as_chunks::<SCALE>().0.iter()) {
                *o += cells.iter().filter(|&&c| pred(c)).count() as u8;
            }
        }
    }
    out
}

impl LumFrame {
    /// Take ownership of a picture.
    #[must_use]
    pub fn new(frame: Frame) -> Self {
        let codes = frame.data();
        let full = (SCALE * SCALE) as u8;
        let black: Vec<bool> = counts(codes, |c| c == 0).iter().map(|&n| n == full).collect();
        let max = codes.iter().copied().max().unwrap_or(0);
        let share = counts(codes, |c| c == max);
        let top = if share.contains(&full) {
            share.iter().map(|&n| n == full).collect()
        } else {
            share.iter().map(|&n| n > 0).collect()
        };
        Self { frame, black, top, distance: OnceCell::new() }
    }

    /// The picture.
    #[must_use]
    pub fn frame(&self) -> &Frame {
        &self.frame
    }

    /// Simulation pixels that are entirely black.
    #[must_use]
    pub fn black(&self) -> &[bool] {
        &self.black
    }

    /// Simulation pixels at the brightest code (fully, or partly when none is full).
    #[must_use]
    pub fn top(&self) -> &[bool] {
        &self.top
    }

    /// `Frame.transmission`: the LCD transmission on the simulation grid.
    #[must_use]
    pub fn transmission(&self, optics: &Optics) -> Vec<f32> {
        shrink_lut(self.frame.data(), &optics.transmission_lut())
    }

    /// `Frame.target`: the ideal luminance, the code shown with a backlight that is full everywhere.
    #[must_use]
    pub fn target(&self, optics: &Optics) -> Vec<f32> {
        let peak = optics.peak as f32;
        shrink_lut(self.frame.data(), &optics.target_lut()).iter().map(|v| peak * v).collect()
    }

    /// `Frame.distance`: chessboard distance in panel pixels from the nearest non-black simulation pixel
    /// (capped at 201 simulation pixels).
    #[must_use]
    pub fn distance(&self) -> &[usize] {
        self.distance.get_or_init(|| chessboard(&self.black))
    }
}

/// Exact chessboard distance (two raster passes), in panel pixels, capped at `201 * SCALE`.
fn chessboard(black: &[bool]) -> Vec<usize> {
    let cap = 201_usize;
    let mut d: Vec<usize> = black.iter().map(|&b| if b { cap } else { 0 }).collect();
    let at = |d: &[usize], x: isize, y: isize| -> usize {
        if x < 0 || y < 0 || x >= W as isize || y >= H as isize {
            cap
        } else {
            d.get(y as usize * W + x as usize).copied().unwrap_or(cap)
        }
    };
    for y in 0..H as isize {
        for x in 0..W as isize {
            let best = [(-1, -1), (0, -1), (1, -1), (-1, 0)]
                .iter()
                .map(|&(dx, dy)| at(&d, x + dx, y + dy))
                .min()
                .unwrap_or(cap);
            if let Some(c) = d.get_mut(y as usize * W + x as usize) {
                *c = (*c).min(best + 1).min(cap);
            }
        }
    }
    for y in (0..H as isize).rev() {
        for x in (0..W as isize).rev() {
            let best =
                [(1, 1), (0, 1), (-1, 1), (1, 0)].iter().map(|&(dx, dy)| at(&d, x + dx, y + dy)).min().unwrap_or(cap);
            if let Some(c) = d.get_mut(y as usize * W + x as usize) {
                *c = (*c).min(best + 1).min(cap);
            }
        }
    }
    d.iter().map(|v| v * SCALE).collect()
}

/// `metrics.render`: luminance in cd/m2 on the simulation grid and the clipped fraction.
#[must_use]
pub fn render(frame: &LumFrame, duty: &Grid, optics: &Optics, comp: Comp, max_gain: f32) -> (Vec<f32>, f64) {
    let light = backlight(duty, optics);
    let (t, clipped) = match comp {
        Comp::None => (frame.transmission(optics), 0.0),
        Comp::Zones | Comp::Model(_) => {
            let estimate = match comp {
                Comp::Model(m) if m == *optics => light.clone(),
                Comp::Model(m) => backlight(duty, &m),
                _ => backlight(duty, &Optics { sigma: 0.05, tail_weight: 0.0, ..Optics::default() }),
            };
            let (code, clipped) = compensate(frame.frame().data(), &estimate, optics.gamma, max_gain);
            (shrink_lut(&code, &optics.transmission_lut()), clipped)
        }
    };
    let (peak, ambient) = (optics.peak as f32, optics.ambient as f32);
    (light.iter().zip(&t).map(|(l, t)| peak * l * t + ambient).collect(), clipped)
}

/// Halo numbers, present when the picture has black.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Halo {
    /// Largest luminance on black.
    pub max_nits: f64,
    /// Distance in panel pixels to the farthest glowing black pixel.
    pub radius_px: usize,
    /// Fraction of all pixels that are black and glowing.
    pub glow_area: f64,
    /// Mean luminance on the black pixels farthest from any lit pixel.
    pub black_far_nits: f64,
}

/// `metrics.still_metrics`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Still {
    /// Mean luminance at the brightest pixels.
    pub highlight_nits: f64,
    /// Mean LED duty over full scale.
    pub power: f64,
    /// Mean absolute PQ error against the target.
    pub pq_error: f64,
    /// Fraction of lit pixels compensation would push more than 5 % over 255.
    pub clipped: f64,
    /// Halo numbers.
    pub halo: Option<Halo>,
}

fn mean_where(values: &[f32], mask: impl Iterator<Item = bool>) -> f64 {
    let (sum, n) =
        values.iter().zip(mask).filter(|(_, m)| *m).fold((0.0_f64, 0_u64), |(s, n), (v, _)| (s + f64::from(*v), n + 1));
    sum / n as f64
}

/// `metrics.still_metrics`; `original` is the intended picture when the host has altered `frame`.
#[must_use]
pub fn still_metrics(
    frame: &LumFrame,
    duty: &Grid,
    optics: &Optics,
    comp: Comp,
    original: Option<&LumFrame>,
    max_gain: f32,
) -> Still {
    let (lum, clipped) = render(frame, duty, optics, comp, max_gain);
    let reference = original.unwrap_or(frame);
    let target = reference.target(optics);
    let pq_error = lum.iter().zip(&target).map(|(&l, &t)| f64::from((pq_f32(l) - pq_f32(t)).abs())).sum::<f64>()
        / lum.len() as f64;
    let mut out = Still {
        highlight_nits: mean_where(&lum, reference.top().iter().copied()),
        power: duty.sum() as f64 / (duty.len() as f64 * PWM_FULL as f64),
        pq_error,
        clipped,
        halo: None,
    };
    let black = reference.black();
    if black.contains(&true) {
        let dist = reference.distance();
        let threshold = (HALO_THRESHOLD + optics.ambient) as f32;
        let glowing =
            |i: usize| black.get(i).copied().unwrap_or(false) && lum.get(i).copied().unwrap_or(0.0) > threshold;
        let farthest = black.iter().zip(dist).filter(|(b, _)| **b).map(|(_, d)| *d).max().unwrap_or(0);
        let far = |i: usize| black.get(i).copied().unwrap_or(false) && dist.get(i).copied().unwrap_or(0) >= farthest;
        let halo_max =
            lum.iter().zip(black).filter(|(_, b)| **b).map(|(l, _)| f64::from(*l)).fold(f64::NEG_INFINITY, f64::max);
        let n = lum.len();
        out.halo = Some(Halo {
            max_nits: halo_max,
            radius_px: (0..n).filter(|&i| glowing(i)).map(|i| dist.get(i).copied().unwrap_or(0)).max().unwrap_or(0),
            glow_area: (0..n).filter(|&i| glowing(i)).count() as f64 / n as f64,
            black_far_nits: mean_where(&lum, (0..n).map(far)),
        });
    }
    out
}
