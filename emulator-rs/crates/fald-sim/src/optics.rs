//! The physical side (`optics.py`): two-Gaussian light spread from the zone map, LCD transmission,
//! pixel compensation. Every number in `Optics` is an assumption, as in the Python model. Arithmetic is
//! `f32` where numpy's is, so the maps agree to a few ulps.

use fald_core::params::{PWM_FULL, SCREEN_H, SCREEN_W};
use fald_core::{Grid, Layout};

/// One simulation pixel is `SCALE` x `SCALE` panel pixels.
pub const SCALE: usize = 5;
/// Simulation grid width.
pub const W: usize = SCREEN_W / SCALE;
/// Simulation grid height.
pub const H: usize = SCREEN_H / SCALE;

/// The Dell's zone pitch in panel pixels.
#[must_use]
pub fn pitch() -> f64 {
    Layout::DELL.pitch()
}

/// Physical assumptions (`optics.Optics`).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Optics {
    /// Core Gaussian of one zone's spread, in zone pitches.
    pub sigma: f64,
    /// Share of the light in the wide second Gaussian.
    pub tail_weight: f64,
    /// Wide Gaussian, zone pitches.
    pub tail_sigma: f64,
    /// LCD native contrast ratio.
    pub contrast: f64,
    /// LCD code to transmission exponent.
    pub gamma: f64,
    /// Peak luminance, cd/m2.
    pub peak: f64,
    /// Reflected ambient light, cd/m2.
    pub ambient: f64,
}

impl Default for Optics {
    fn default() -> Self {
        Self {
            sigma: 0.6,
            tail_weight: 0.15,
            tail_sigma: 1.5,
            contrast: 1000.0,
            gamma: 2.2,
            peak: 1200.0,
            ambient: 0.0,
        }
    }
}

impl Optics {
    /// Transmission of every panel code (`Optics.transmission`).
    #[must_use]
    pub fn transmission_lut(&self) -> [f32; 256] {
        let leak = (1.0 / self.contrast) as f32;
        let k = (1.0 - 1.0 / self.contrast) as f32;
        let mut lut = [0.0_f32; 256];
        for (c, v) in lut.iter_mut().enumerate() {
            *v = leak + k * (c as f32 / 255.0).powf(self.gamma as f32);
        }
        lut
    }

    /// `(code / 255) ** gamma` per code, the ideal (full backlight) transmission.
    #[must_use]
    pub fn target_lut(&self) -> [f32; 256] {
        let mut lut = [0.0_f32; 256];
        for (c, v) in lut.iter_mut().enumerate() {
            *v = (c as f32 / 255.0).powf(self.gamma as f32);
        }
        lut
    }
}

/// Abramowitz and Stegun 7.1.26 (error below 2e-7), as in the Python model.
fn erf(x: f64) -> f64 {
    let t = 1.0 / (1.0 + 0.327_591_1 * x.abs());
    let poly =
        t * (0.254_829_592 + t * (-0.284_496_736 + t * (1.421_413_741 + t * (-1.453_152_027 + t * 1.061_405_429))));
    x.signum() * (1.0 - poly * (-x * x).exp())
}

/// `optics.weights`: (samples x zones) shares of the light, rows summing to 1, cavity walls as mirrors.
#[must_use]
pub fn weights(samples: usize, zones: usize, zone_px: usize, sigma_px: f64) -> Vec<f32> {
    let edges: Vec<usize> = (0..=zones).map(|z| z * zone_px).collect();
    edge_weights(samples, &edges, sigma_px)
}

/// `optics.edge_weights`: `weights` for zones between the given borders (panel pixels, from 0).
#[must_use]
pub fn edge_weights(samples: usize, edges: &[usize], sigma_px: f64) -> Vec<f32> {
    let zones = edges.len().saturating_sub(1);
    let size = edges.last().copied().unwrap_or(0) as f64;
    let s = sigma_px * 2.0_f64.sqrt();
    let mut out = Vec::with_capacity(samples * zones);
    for i in 0..samples {
        let x = (i as f64 + 0.5) * size / samples as f64;
        let row: Vec<f64> = edges
            .windows(2)
            .map(|edge| {
                let left = edge[0] as f64;
                let zp = (edge[1] - edge[0]) as f64;
                [left, -left - zp, 2.0 * size - left - zp]
                    .iter()
                    .map(|lo| 0.5 * (erf((x - lo) / s) - erf((x - lo - zp) / s)))
                    .sum::<f64>()
            })
            .collect();
        let total: f64 = row.iter().sum();
        out.extend(row.iter().map(|v| (v / total) as f32));
    }
    out
}

/// `wy @ level @ wx.T` in `f32`: `level` is `down` x `across` zones, `wy` height x zones-down, `columns` the
/// transpose of `wx` (zones-across x width). Each output is summed in zone order; going zone by zone over whole rows
/// lets the compiler vectorise without changing that order.
fn product(level: &[f32], wy: &[f32], columns: &[f32], layout: Layout, width: usize, height: usize) -> Vec<f32> {
    let (across, down) = (layout.cols(), layout.rows());
    let mut mid = vec![0.0_f32; height * across];
    for (row, w) in mid.chunks_mut(across).zip(wy.chunks(down)) {
        for (k, lv) in level.chunks(across).enumerate() {
            let wk = w.get(k).copied().unwrap_or(0.0);
            for (m, l) in row.iter_mut().zip(lv) {
                *m += wk * l;
            }
        }
    }
    let mut out = vec![0.0_f32; width * height];
    for (orow, mrow) in out.chunks_mut(width).zip(mid.chunks(across)) {
        for (&m, column) in mrow.iter().zip(columns.chunks_exact(width)) {
            for (o, &w) in orow.iter_mut().zip(column) {
                *o += m * w;
            }
        }
    }
    out
}

/// The weights of one optics on one grid, computed once and used for any number of duty maps.
#[derive(Clone, Debug)]
pub struct Kernel {
    layout: Layout,
    width: usize,
    height: usize,
    /// Per Gaussian with a share: (share, `wy`, transposed `wx`).
    parts: Vec<(f32, Vec<f32>, Vec<f32>)>,
}

impl Kernel {
    /// The kernel of `optics` on a `width` x `height` grid, for the Dell's zone grid.
    #[must_use]
    pub fn new(optics: &Optics, width: usize, height: usize) -> Self {
        Self::on(optics, Layout::DELL, width, height)
    }

    /// The same for any zone grid; the sigmas are in that grid's zone pitches.
    #[must_use]
    pub fn on(optics: &Optics, layout: Layout, width: usize, height: usize) -> Self {
        let (xs, ys) = (layout.x_edges(), layout.y_edges());
        let (wide, narrow) = (optics.tail_weight, 1.0 - optics.tail_weight);
        let parts = [(narrow, optics.sigma), (wide, optics.tail_sigma)]
            .into_iter()
            .filter(|&(share, _)| share != 0.0)
            .map(|(share, sigma)| {
                let wx = edge_weights(width, &xs, sigma * layout.pitch());
                let columns =
                    (0..layout.cols()).flat_map(|z| wx.iter().skip(z).step_by(layout.cols()).copied()).collect();
                (share as f32, edge_weights(height, &ys, sigma * layout.pitch()), columns)
            })
            .collect();
        Self { layout, width, height, parts }
    }

    /// Relative light from a row-major map of relative LED output, one value per zone of this kernel's grid.
    #[must_use]
    pub fn spread(&self, level: &[f32]) -> Vec<f32> {
        let mut out = vec![0.0_f32; self.width * self.height];
        for (share, wy, columns) in &self.parts {
            let part = product(level, wy, columns, self.layout, self.width, self.height);
            for (o, p) in out.iter_mut().zip(&part) {
                *o += share * p;
            }
        }
        out
    }
}

/// `optics.spread`: relative light on a `width` x `height` grid from the Dell's 16x24 map of relative LED output.
#[must_use]
pub fn spread(level: &[f32], optics: &Optics, width: usize, height: usize) -> Vec<f32> {
    Kernel::new(optics, width, height).spread(level)
}

/// LED output 0..1 as the drivers see it (`duty >> 4`, assumed linear in light).
#[must_use]
pub fn relative_level(duty: &Grid) -> Vec<f32> {
    duty.data().iter().map(|&d| ((d >> 4) * 16) as f32 / PWM_FULL as f32).collect()
}

/// `optics.backlight`: relative backlight (1 = every zone at 1600) on the simulation grid.
#[must_use]
pub fn backlight(duty: &Grid, optics: &Optics) -> Vec<f32> {
    let layout = Layout::new(duty.width(), duty.height()).unwrap_or_default();
    Kernel::on(optics, layout, W, H).spread(&relative_level(duty))
}

/// `optics.shrink` of `lut[code]`: the mean over `SCALE` x `SCALE` panel pixels.
#[must_use]
pub fn shrink_lut(codes: &[u8], lut: &[f32; 256]) -> Vec<f32> {
    let at = |c: u8| lut.get(usize::from(c)).copied().unwrap_or(0.0);
    let mut out = vec![0.0_f32; W * H];
    for (sy, orow) in out.chunks_mut(W).enumerate() {
        for dy in 0..SCALE {
            let start = (sy * SCALE + dy) * SCREEN_W;
            let Some(row) = codes.get(start..start + SCREEN_W) else { continue };
            for (o, cells) in orow.iter_mut().zip(row.as_chunks::<SCALE>().0.iter()) {
                *o += cells.iter().map(|&c| at(c)).sum::<f32>();
            }
        }
    }
    for o in &mut out {
        *o /= (SCALE * SCALE) as f32;
    }
    out
}

/// How pixel compensation estimates the backlight (`render`'s `comp`).
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Comp {
    /// No compensation.
    None,
    /// Each block's own zone level, no spread model (`"zones"`).
    Zones,
    /// The backlight of these optics (the true ones, or a wrong set).
    Model(Optics),
}

/// `optics.compensate`: raise panel codes by `(1/estimate)^(1/gamma)`. Returns the new codes and the fraction of
/// non-black pixels that would need more than 5 % over 255.
#[must_use]
pub fn compensate(code: &[u8], estimate: &[f32], gamma: f64, max_gain: f32) -> (Vec<u8>, f64) {
    let floor = (1.0_f64 / 1024.0) as f32;
    let exponent = (-1.0 / gamma) as f32;
    let gain: Vec<f32> = estimate.iter().map(|&e| e.max(floor).powf(exponent).min(max_gain)).collect();
    let mut out = vec![0_u8; code.len()];
    let (mut lit, mut over) = (0_u64, 0_u64);
    for (y, (orow, crow)) in out.chunks_mut(SCREEN_W).zip(code.chunks(SCREEN_W)).enumerate() {
        let grow = gain.get(y / SCALE * W..).unwrap_or(&[]);
        for (x, (o, &c)) in orow.iter_mut().zip(crow).enumerate() {
            let wanted = f32::from(c) * grow.get(x / SCALE).copied().unwrap_or(1.0);
            if c > 0 {
                lit += 1;
                over += u64::from(wanted > 255.0 * 1.05);
            }
            *o = wanted.round_ties_even().clamp(0.0, 255.0) as u8;
        }
    }
    (out, if lit == 0 { 0.0 } else { over as f64 / lit as f64 })
}
