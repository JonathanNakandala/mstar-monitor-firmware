//! `video.VFrame`: statistics and the 768x432 linear picture of one frame, and `video.luminance`.

use fald_core::Frame;
use fald_core::Stats;

use crate::optics::{H, Optics, W, backlight, shrink_lut};
use fald_core::Grid;

/// Statistics blocks per zone of the video model (`ideas.SUB_X`, `ideas.SUB_Y`).
pub const SUB: (usize, usize) = (2, 3);
/// The gamma of the video model's linear picture.
pub const GAMMA: f64 = 2.2;

/// Round to the nearest `f16` value (ties to even) and back, as `astype(np.float16)` then `astype(float32)`.
#[must_use]
pub fn through_f16(x: f32) -> f32 {
    if x == 0.0 || !x.is_finite() {
        return x;
    }
    let exponent = i32::try_from((x.to_bits() >> 23) & 0xFF).unwrap_or(127) - 127;
    let quantum = 2.0_f32.powi(exponent.max(-14) - 10);
    let rounded = (x / quantum).round_ties_even() * quantum;
    rounded.min(65504.0)
}

/// Statistics and the linear light of one picture.
#[derive(Clone, Debug)]
pub struct VFrame {
    /// Zone statistics (16x24) and the finer 2x3 blocks.
    pub stats: Stats,
    /// `shrink(lut[code])` stored as `f16`, on the simulation grid.
    pub linear: Vec<f32>,
}

impl VFrame {
    /// Statistics and linear picture of `frame`.
    #[must_use]
    pub fn new(frame: &Frame) -> Self {
        let mut lut = [0.0_f32; 256];
        for (c, v) in lut.iter_mut().enumerate() {
            *v = (c as f64 / 255.0).powf(GAMMA) as f32;
        }
        let linear = shrink_lut(frame.data(), &lut).into_iter().map(through_f16).collect();
        Self { stats: frame.stats(SUB.0, SUB.1), linear }
    }
}

/// `video.light_of` for the compensation gain: `min(max(estimate, 1/1024) ** (-1/2.2), max_gain) ** 2.2`.
#[must_use]
pub fn comp_gain(duty: &Grid, model: &Optics, max_gain: f32) -> Vec<f32> {
    let floor = (1.0_f64 / 1024.0) as f32;
    let (minus, plus) = ((-1.0 / GAMMA) as f32, GAMMA as f32);
    backlight(duty, model).iter().map(|&e| e.max(floor).powf(minus).min(max_gain).powf(plus)).collect()
}

/// `video.luminance`: `peak * light * where(linear > 0, leak + (1 - leak) * x, leak)`, `x` the linear picture,
/// optionally amplified by `gain` and capped at 1.
#[must_use]
pub fn luminance(linear: &[f32], light: &[f32], gain: Option<&[f32]>, optics: &Optics) -> Vec<f32> {
    let leak = (1.0 / optics.contrast) as f32;
    let rest = (1.0 - 1.0 / optics.contrast) as f32;
    let peak = optics.peak as f32;
    let mut out = Vec::with_capacity(W * H);
    for (i, (&lin, &l)) in linear.iter().zip(light).enumerate() {
        let x = gain.map_or(lin, |g| (lin * g.get(i).copied().unwrap_or(1.0)).min(1.0));
        out.push(peak * l * if lin > 0.0 { leak + rest * x } else { leak });
    }
    out
}
