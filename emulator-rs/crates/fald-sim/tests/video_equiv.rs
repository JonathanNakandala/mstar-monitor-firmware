//! `VFrame.linear`, `video.luminance`, `play`, `step_response`, `still_response` against the Python model
//! (`vectors/optics.tsv`). The dimmer is fald-core's with the same synthetic tables (A for input 1 and output 3).
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::float_cmp,
    clippy::cast_precision_loss
)]

use std::collections::{BTreeMap, HashMap};

use fald_core::{Curve, Dimmer, Firmware, Grid, Params, video};
use fald_sim::Optics;
use fald_sim::drivers::{VideoComp, play, step_response, still_response};
use fald_sim::optics::{H, W, backlight};
use fald_sim::vframe::{VFrame, comp_gain, luminance, through_f16};

/// Relative tolerance of the maps and of the driver results.
const REL: f64 = 2e-3;
/// Absolute slack, in 10-bit PQ codes, for `flicker` and `flicker99`. They are differences of `f32` PQ codes of
/// nearly equal pictures, and compensation leaves them so small that rounding is a visible share: the last bit of
/// the C library's `powf` (macOS and glibc differ) moves the compensated `flicker99` by up to 5e-5 codes.
const PQ_NOISE: f64 = 1e-4;

fn vectors() -> HashMap<(String, String), String> {
    include_str!("../vectors/optics.tsv")
        .lines()
        .map(|l| {
            let mut it = l.splitn(3, '\t');
            let (c, f, v) = (it.next().unwrap(), it.next().unwrap(), it.next().unwrap_or(""));
            ((c.to_string(), f.to_string()), v.to_string())
        })
        .collect()
}

fn floats(v: &HashMap<(String, String), String>, c: &str, f: &str) -> Vec<f64> {
    v[&(c.to_string(), f.to_string())].split_whitespace().map(|t| t.parse().unwrap()).collect()
}

fn row(v: &HashMap<(String, String), String>, case: &str) -> BTreeMap<String, f64> {
    v[&(case.to_string(), "row".to_string())]
        .split_whitespace()
        .map(|t| t.split_once('=').unwrap())
        .map(|(k, x)| (k.to_string(), x.parse().unwrap()))
        .collect()
}

fn table_a() -> Vec<i64> {
    (0..256).map(|i| (255.0 * (f64::from(i) / 255.0).powf(0.8)).round_ties_even() as i64).collect()
}

fn dimmer() -> Dimmer {
    let mut ins = vec![None; 16];
    ins[1] = Some(table_a());
    let mut outs = vec![None; 16];
    outs[3] = Some(table_a());
    let fw = Firmware { input_curves: ins, output_curves: outs };
    Dimmer::new(fw, Params { input_curve: Curve::Index(1), output_curve: Curve::Index(3), ..Params::default() })
}

fn check(got: &BTreeMap<&str, f64>, want: &BTreeMap<String, f64>, what: &str) {
    assert_eq!(
        got.keys().copied().collect::<Vec<_>>(),
        want.keys().map(String::as_str).collect::<Vec<_>>(),
        "{what}: keys"
    );
    for (k, w) in want {
        let g = got[k.as_str()];
        let err = (g - w).abs() / w.abs().max(1e-3);
        eprintln!("{what} {k}: {g} vs {w} ({err:.1e})");
        let noise = if k.starts_with("flicker") { PQ_NOISE } else { 0.0 };
        assert!(err <= REL || (g - w).abs() <= noise, "{what} {k}: {g} vs {w}");
    }
}

fn worst(got: &[f32], want: &[f64], stride: usize, what: &str) {
    let mut samples = Vec::new();
    for y in (0..H).step_by(stride) {
        for x in (0..W).step_by(stride) {
            samples.push(f64::from(got[y * W + x]));
        }
    }
    assert_eq!(samples.len(), want.len(), "{what}");
    let err = samples.iter().zip(want).map(|(g, w)| (g - w).abs() / w.abs().max(1e-3)).fold(0.0, f64::max);
    eprintln!("{what}: worst relative error {err:.2e}");
    assert!(err <= 2e-4, "{what}: {err}");
}

#[test]
fn f16_rounding() {
    assert_eq!(through_f16(1.0), 1.0);
    assert_eq!(through_f16(0.0), 0.0);
    assert_eq!(through_f16(1.0 + 2.0_f32.powi(-12)), 1.0); // below half a quantum of 2^-10
    assert_eq!(through_f16(1.0 + 3.0 * 2.0_f32.powi(-12)), 1.0 + 2.0_f32.powi(-10));
    assert_eq!(through_f16(2.0_f32.powi(-26)), 0.0); // below half the smallest subnormal
    assert_eq!(through_f16(1e-6), 17.0 * 2.0_f32.powi(-24)); // subnormal: 1e-6 / 2^-24 = 16.78
}

#[test]
fn linear_and_luminance_match_python() {
    let v = vectors();
    let frame = video::scene("highlight").unwrap().frame(30);
    let vf = VFrame::new(&frame);
    worst(&vf.linear, &floats(&v, "vlinear", "linear"), 4, "linear");
    let sum: f64 = vf.linear.iter().map(|&x| f64::from(x)).sum();
    assert!((sum - floats(&v, "vlinear", "linear_sum")[0]).abs() < 1e-6 * sum);
    let optics = Optics::default();
    for (tag, comp) in [("plain", None), ("comp", Some(VideoComp { model: optics, max_gain: 4.0 }))] {
        let case = format!("vlum_{tag}");
        let duty = Grid::from_vec(24, 16, floats(&v, &case, "duty").iter().map(|&d| d as i64).collect()).unwrap();
        let gain = comp.map(|c| comp_gain(&duty, &c.model, c.max_gain));
        let lum = luminance(&vf.linear, &backlight(&duty, &optics), gain.as_deref(), &optics);
        worst(&lum, &floats(&v, &case, "lum"), 8, &case);
    }
}

fn frames_of(name: &str, count: usize) -> Vec<VFrame> {
    let scene = video::scene(name).unwrap();
    (0..count).map(|i| VFrame::new(&scene.frame(i))).collect()
}

#[test]
fn play_matches_python() {
    let v = vectors();
    let optics = Optics::default();
    for (name, count) in [("blink", 70), ("highlight", 50)] {
        let frames = frames_of(name, count);
        for (tag, comp) in [("plain", None), ("comp", Some(VideoComp { model: optics, max_gain: 4.0 }))] {
            let got = play(dimmer, &frames, &optics, 1, comp);
            check(&got, &row(&v, &format!("play_{name}_{tag}")), &format!("play {name} {tag}"));
        }
    }
}

#[test]
fn step_and_still_response_match_python() {
    let v = vectors();
    let optics = Optics::default();
    let (rise, fall) = step_response(dimmer, &optics, 1);
    let want = row(&v, "step_response");
    assert_eq!((rise, fall), (want["rise_ms"], want["fall_ms"]));
    for (case, comp) in
        [("still_response", None), ("still_response_comp", Some(VideoComp { model: optics, max_gain: 4.0 }))]
    {
        let got = still_response(dimmer, &optics, comp);
        let got: BTreeMap<&str, f64> = got.iter().map(|(k, x)| (k.as_str(), *x)).collect();
        check(&got, &row(&v, case), case);
    }
}
