//! The drivers of `video.py`: `play`, `step_response`, `still_response`, over a fald-core `Dimmer`.

use std::collections::BTreeMap;

use fald_core::metrics::{FrameInputs, aggregate, frame_row, halo_summary, step_times};
use fald_core::patterns::{blank, boxed, subtitle, window};
use fald_core::{Dimmer, Grid};

use crate::lum::pq_f32;
use crate::optics::{H, Optics, W, backlight};
use crate::vframe::{VFrame, comp_gain, luminance};

/// Unscored lead-in copies of the first frame (`video.LEAD_IN`).
pub const LEAD_IN: usize = 60;

/// Compensation of the video model: the gain from an assumed optics model, capped at `max_gain`.
#[derive(Clone, Copy, Debug)]
pub struct VideoComp {
    /// What compensation believes about the optics (`video.a_model`).
    pub model: Optics,
    /// Cap on the code gain.
    pub max_gain: f32,
}

fn sub3(v: &[f32]) -> Vec<f64> {
    (0..H / 3)
        .flat_map(|y| (0..W / 3).map(move |x| (y, x)))
        .filter_map(|(y, x)| v.get((3 * y + 1) * W + 3 * x + 1))
        .map(|&a| f64::from(a))
        .collect()
}

fn pqs(v: &[f64]) -> Vec<f64> {
    v.iter().map(|&x| f64::from(pq_f32(x as f32))).collect()
}

fn lum_of(f: &VFrame, duty: &Grid, optics: &Optics, comp: Option<VideoComp>) -> Vec<f32> {
    let gain = comp.map(|c| comp_gain(duty, &c.model, c.max_gain));
    luminance(&f.linear, &backlight(duty, optics), gain.as_deref(), optics)
}

/// `video.play`: mean of the per-frame metrics, with the dimming interrupt `latency` updates behind the picture.
#[must_use]
pub fn play(
    make: impl Fn() -> Dimmer,
    frames: &[VFrame],
    optics: &Optics,
    latency: usize,
    comp: Option<VideoComp>,
) -> BTreeMap<&'static str, f64> {
    let (mut algo, still) = (make(), make());
    let seq: Vec<&VFrame> =
        std::iter::repeat_n(frames.first(), LEAD_IN).chain(frames.iter().map(Some)).flatten().collect();
    let (mut queue, mut rows) = (Vec::<Grid>::new(), Vec::new());
    let mut previous: Option<(Vec<f64>, Vec<f64>)> = None;
    for (i, f) in seq.iter().enumerate() {
        queue.push(algo.frame(&f.stats.avg, &f.stats.max).0);
        let Some(duty) = queue.get((queue.len() - 1).saturating_sub(latency)) else { continue };
        if i + 1 < LEAD_IN {
            continue;
        }
        let lum = lum_of(f, duty, optics, comp);
        let code_pq = pqs(&sub3(&lum));
        let lin = sub3(&f.linear);
        if i >= LEAD_IN
            && let Some((prev_lin, prev_pq)) = &previous
        {
            let target: Vec<f32> = f.linear.iter().map(|&l| optics.peak as f32 * l).collect();
            let steady = still.steady(&f.stats.avg, &f.stats.max).0;
            let steady_pq = pqs(&sub3(&lum_of(f, &steady, optics, comp)));
            let row = frame_row(&FrameInputs {
                lum: &sub3(&lum),
                lin: &lin,
                target: &sub3(&target),
                code_pq: &code_pq,
                steady_pq: &steady_pq,
                prev_lin,
                prev_pq,
                duty_sum: duty.sum() as f64,
                duty_len: duty.len(),
            });
            rows.push(row);
        }
        previous = Some((lin, code_pq));
    }
    aggregate(&rows)
}

/// `video.step_response`: black, a 640x540 square, black; rise to 90 % and fall to 10 % of the backlight, in ms.
#[must_use]
pub fn step_response(make: impl Fn() -> Dimmer, optics: &Optics, latency: usize) -> (f64, f64) {
    let (on, off) = (VFrame::new(&boxed(1920, 1080, 640, 540, 255, 0)), VFrame::new(&blank(0)));
    let mut algo = make();
    let mut queue = Vec::<Grid>::new();
    let mut seen = Vec::new();
    for f in std::iter::repeat_n(&off, 3).chain(std::iter::repeat_n(&on, 180)).chain(std::iter::repeat_n(&off, 180)) {
        queue.push(algo.frame(&f.stats.avg, &f.stats.max).0);
        let duty = queue.get((queue.len() - 1).saturating_sub(latency));
        seen.push(duty.map_or(0.0, |d| f64::from(backlight(d, optics).get(216 * W + 384).copied().unwrap_or(0.0))));
    }
    let (rise, fall) = step_times(&seen, 3, 180);
    (rise, fall)
}

/// `video.still_response`: settled halo on black (`dot`, `text`) and window luminance (`w1`, `w10`, `w100`).
#[must_use]
pub fn still_response(make: impl Fn() -> Dimmer, optics: &Optics, comp: Option<VideoComp>) -> BTreeMap<String, f64> {
    let algo = make();
    let bright = fald_core::metrics::bright() as f32;
    let pictures = [
        ("dot", boxed(fald_core::patterns::CX, fald_core::patterns::CY, 100, 100, 255, 0)),
        ("text", subtitle(255, 0)),
        ("w1", window(1.0)),
        ("w10", window(10.0)),
        ("w100", window(100.0)),
    ];
    let mut out = BTreeMap::new();
    for (name, frame) in &pictures {
        let f = VFrame::new(frame);
        let lum = lum_of(&f, &algo.steady(&f.stats.avg, &f.stats.max).0, optics, comp);
        if matches!(*name, "dot" | "text") {
            let on_black: Vec<f64> =
                lum.iter().zip(&f.linear).filter(|(_, l)| **l == 0.0).map(|(v, _)| f64::from(*v)).collect();
            let (halo, glow) = halo_summary(&on_black);
            out.insert(format!("{name}_halo"), halo);
            out.insert(format!("{name}_glow"), glow);
        } else {
            let hot: Vec<f64> =
                lum.iter().zip(&f.linear).filter(|(_, l)| **l >= bright).map(|(v, _)| f64::from(*v)).collect();
            out.insert((*name).to_string(), hot.iter().sum::<f64>() / hot.len() as f64);
        }
    }
    out
}
