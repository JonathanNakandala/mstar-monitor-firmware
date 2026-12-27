//! Numbers from luminance series and pictures (`metrics.py`, the arithmetic of `video.play`,
//! `video.step_response`, `video.still_response`). The luminance itself comes from the optics model, not from
//! here: every function takes plain `f64` slices.

use std::collections::BTreeMap;

/// Frame rate assumed for the dimming interrupt.
pub const FPS: f64 = 60.0;
/// Luminance (cd/m2) above which a black pixel counts as glowing.
pub const HALO_THRESHOLD: f64 = 0.05;
/// `video.BRIGHT`, computed exactly like Python: `(200 / 255) ** 2.2`.
#[must_use]
pub fn bright() -> f64 {
    (200.0_f64 / 255.0).powf(2.2)
}

/// SMPTE ST 2084 code value on a 10-bit scale.
#[must_use]
pub fn pq(nits: f64) -> f64 {
    let (m1, m2) = (2610.0 / 16384.0, 2523.0 / 4096.0 * 128.0);
    let (c1, c2, c3) = (3424.0 / 4096.0, 2413.0 / 4096.0 * 32.0, 2392.0 / 4096.0 * 32.0);
    let y = (nits.clamp(0.0, 10000.0) / 10000.0).powf(m1);
    1023.0 * ((c1 + c2 * y) / (1.0 + c3 * y)).powf(m2)
}

/// Mean of a slice (NaN when empty, like `numpy.mean`).
#[must_use]
pub fn mean(values: &[f64]) -> f64 {
    values.iter().sum::<f64>() / values.len() as f64
}

/// `numpy.percentile(values, q)` with linear interpolation.
#[must_use]
pub fn percentile(values: &[f64], q: f64) -> f64 {
    let mut sorted = values.to_vec();
    sorted.sort_by(f64::total_cmp);
    let last = sorted.len().saturating_sub(1);
    let pos = q / 100.0 * last as f64;
    let lo = pos.floor();
    let frac = pos - lo;
    let at = |i: f64| sorted.get(i as usize).copied().unwrap_or(f64::NAN);
    let (low, high) = (at(lo), at((lo + 1.0).min(last as f64)));
    if frac >= 0.5 { high - (high - low) * (1.0 - frac) } else { low + (high - low) * frac }
}

/// Index of the first true entry, or `none` when there is none.
fn first(cond: impl Iterator<Item = bool>, none: usize) -> usize {
    cond.enumerate().find_map(|(i, c)| c.then_some(i)).unwrap_or(none)
}

/// Rise (to 90 % of the final level) and fall (to 10 %) times in ms of a step response: `series[lead..lead+frames]`
/// is the rise, the rest the fall. Same arithmetic as `metrics.step_metrics` and `video.step_response`.
#[must_use]
pub fn step_times(series: &[f64], lead: usize, frames: usize) -> (f64, f64) {
    let rise = series.get(lead..lead + frames).unwrap_or(&[]);
    let fall = series.get(lead + frames..).unwrap_or(&[]);
    let final_level = rise.last().copied().unwrap_or(0.0);
    let r = first(rise.iter().map(|&v| v >= 0.9 * final_level), frames);
    let f = first(fall.iter().map(|&v| v <= 0.1 * final_level), frames);
    (r as f64 * 1000.0 / FPS, f as f64 * 1000.0 / FPS)
}

/// The moving-square summary of `metrics.moving_metrics`.
#[derive(Clone, Debug, PartialEq)]
pub struct Moving {
    /// Mean luminance of the square.
    pub moving_nits: f64,
    /// Mean of moving / still.
    pub moving_vs_still: f64,
    /// (max - min) / mean of that ratio.
    pub pumping: f64,
    /// (max - min) / mean of the still reference.
    pub still_position_ripple: f64,
    /// Largest frame-to-frame jump relative to the mean.
    pub max_frame_jump: f64,
    /// Mean luminance where the square was a few frames ago.
    pub trail_nits: f64,
}

/// `moving_metrics` after the renders: `means` and `still` per frame (the first 5 are skipped), `trail` samples.
#[must_use]
pub fn moving_summary(means: &[f64], still: &[f64], trail: &[f64]) -> Moving {
    let (m, r) = (means.get(5..).unwrap_or(&[]), still.get(5..).unwrap_or(&[]));
    let ratio: Vec<f64> = m.iter().zip(r).map(|(a, b)| a / b).collect();
    let span = |s: &[f64]| {
        let hi = s.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        let lo = s.iter().copied().fold(f64::INFINITY, f64::min);
        (hi - lo) / mean(s)
    };
    let jump = m.iter().zip(m.iter().skip(1)).map(|(a, b)| (b - a).abs()).fold(f64::NEG_INFINITY, f64::max);
    Moving {
        moving_nits: mean(m),
        moving_vs_still: mean(&ratio),
        pumping: span(&ratio),
        still_position_ripple: span(r),
        max_frame_jump: jump / mean(m),
        trail_nits: if trail.is_empty() { 0.0 } else { mean(trail) },
    }
}

/// `metrics.flicker_metric` after the renders: peak-to-peak swing relative to the mean.
#[must_use]
pub fn flicker_swing(seen: &[f64]) -> f64 {
    let hi = seen.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let lo = seen.iter().copied().fold(f64::INFINITY, f64::min);
    (hi - lo) / mean(seen)
}

/// `video.still_response`: the 99.9th percentile of the luminance on black pixels and the fraction above 0.05.
#[must_use]
pub fn halo_summary(lum_on_black: &[f64]) -> (f64, f64) {
    let glow = lum_on_black.iter().filter(|&&v| v > HALO_THRESHOLD).count() as f64 / lum_on_black.len() as f64;
    (percentile(lum_on_black, 99.9), glow)
}

/// Inputs of one scored frame (`video.play`), all on the sampled grid: `lum` the simulated luminance, `lin` the
/// linear picture, `target` the ideal luminance, `code_pq` and `steady_pq` the PQ codes of `lum` and of the
/// still-picture result, `prev_lin` and `prev_pq` those of the previous frame.
#[derive(Clone, Copy, Debug)]
pub struct FrameInputs<'a> {
    /// Simulated luminance.
    pub lum: &'a [f64],
    /// Linear picture.
    pub lin: &'a [f64],
    /// Ideal luminance.
    pub target: &'a [f64],
    /// PQ code of `lum`.
    pub code_pq: &'a [f64],
    /// PQ code of the steady-state result.
    pub steady_pq: &'a [f64],
    /// Previous linear picture.
    pub prev_lin: &'a [f64],
    /// Previous PQ code.
    pub prev_pq: &'a [f64],
    /// Sum of the LED duty values.
    pub duty_sum: f64,
    /// Number of LEDs.
    pub duty_len: usize,
}

fn pick(values: &[f64], mask: &[bool]) -> Vec<f64> {
    values.iter().zip(mask).filter(|(_, m)| **m).map(|(v, _)| *v).collect()
}

/// The per-frame metrics row of `video.play`; a key is absent when its mask is empty.
#[must_use]
pub fn frame_row(f: &FrameInputs<'_>) -> BTreeMap<&'static str, f64> {
    let mut row = BTreeMap::new();
    let err: Vec<f64> = f.target.iter().map(|&t| pq(t)).collect();
    let abs_mean = |a: &[f64], b: &[f64]| mean(&a.iter().zip(b).map(|(x, y)| (x - y).abs()).collect::<Vec<_>>());
    row.insert("lag", abs_mean(f.code_pq, f.steady_pq));
    row.insert("error", abs_mean(f.code_pq, &err));
    row.insert("power", f.duty_sum / (f.duty_len as f64 * crate::params::PWM_FULL as f64));
    let b = bright();
    let bright_mask: Vec<bool> = f.lin.iter().map(|&l| l >= b).collect();
    if bright_mask.contains(&true) {
        row.insert("highlight", mean(&pick(f.lum, &bright_mask)));
    }
    let seen: Vec<bool> = f.target.iter().map(|&t| t > 1.0).collect();
    if seen.contains(&true) {
        let under: Vec<f64> = f
            .lum
            .iter()
            .zip(f.target)
            .zip(&seen)
            .filter(|(_, s)| **s)
            .map(|((l, t), _)| f64::from(u8::from(*l < 0.5 * t)))
            .collect();
        row.insert("underlit", mean(&under));
    }
    let black: Vec<bool> = f.lin.iter().map(|&l| l == 0.0).collect();
    let dim_limit = (32.0_f64 / 255.0).powf(2.2);
    let dim: Vec<bool> = f.lin.iter().map(|&l| l <= dim_limit).collect();
    if black.contains(&true) {
        let on_black = pick(f.lum, &black);
        row.insert("black", mean(&on_black));
        row.insert("black99", percentile(&on_black, 99.0));
    } else if dim.contains(&true) {
        row.insert("black", mean(&pick(f.lum, &dim)));
    }
    let still: Vec<bool> = f.lin.iter().zip(f.prev_lin).map(|(a, b)| (a - b).abs() < 1e-4).collect();
    if still.contains(&true) {
        let diffs: Vec<f64> = f.code_pq.iter().zip(f.prev_pq).map(|(a, b)| (a - b).abs()).collect();
        let jump = pick(&diffs, &still);
        row.insert("flicker", mean(&jump));
        row.insert("flicker99", percentile(&jump, 99.0));
    }
    row
}

/// The mean of each key over the rows that have it, plus `power_max` (`video.play`'s last lines).
#[must_use]
pub fn aggregate(rows: &[BTreeMap<&'static str, f64>]) -> BTreeMap<&'static str, f64> {
    let mut out = BTreeMap::new();
    let keys: std::collections::BTreeSet<&'static str> = rows.iter().flat_map(|r| r.keys().copied()).collect();
    for k in keys {
        let vals: Vec<f64> = rows.iter().filter_map(|r| r.get(k).copied()).collect();
        out.insert(k, mean(&vals));
    }
    out.insert("power_max", rows.iter().filter_map(|r| r.get("power").copied()).fold(f64::NEG_INFINITY, f64::max));
    out
}
