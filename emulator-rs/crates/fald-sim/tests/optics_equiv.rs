//! Luminance maps, masks and still metrics against the Python model (`vectors/optics.tsv`, written by
//! `simulators/fald_sim/export_fald_optics.py`). Maps compare on a stride grid within `REL`; integer facts are exact.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::float_cmp,
    clippy::cast_precision_loss
)]

use std::collections::HashMap;

use fald_core::{Grid, patterns};
use fald_sim::lum::{LumFrame, render, still_metrics};
use fald_sim::optics::{H, W, backlight, weights};
use fald_sim::{Comp, Optics};

/// Stated tolerance for maps: error / max(|expected|, `FLOOR`) at most `REL`.
const REL: f64 = 2e-4;
const FLOOR: f64 = 1e-3;

struct Vectors(HashMap<(String, String), String>, Vec<String>);

impl Vectors {
    fn load() -> Self {
        let text = include_str!("../vectors/optics.tsv");
        let (mut map, mut cases) = (HashMap::new(), Vec::new());
        for line in text.lines() {
            let mut it = line.splitn(3, '\t');
            let (c, f, v) = (it.next().unwrap(), it.next().unwrap(), it.next().unwrap_or(""));
            if !cases.iter().any(|x| x == c) {
                cases.push(c.to_string());
            }
            map.insert((c.to_string(), f.to_string()), v.to_string());
        }
        Self(map, cases)
    }

    fn raw(&self, c: &str, f: &str) -> &str {
        self.0.get(&(c.to_string(), f.to_string())).unwrap_or_else(|| panic!("missing {c}/{f}"))
    }

    fn floats(&self, c: &str, f: &str) -> Vec<f64> {
        self.raw(c, f).split_whitespace().map(|t| t.parse().unwrap()).collect()
    }

    fn one(&self, c: &str, f: &str) -> f64 {
        self.floats(c, f)[0]
    }
}

fn kv(text: &str) -> HashMap<&str, f64> {
    text.split_whitespace().filter_map(|t| t.split_once('=')).map(|(k, v)| (k, v.parse().unwrap())).collect()
}

fn optics_of(text: &str) -> Optics {
    let m = kv(text);
    Optics {
        sigma: m["sigma"],
        tail_weight: m["tail_weight"],
        tail_sigma: m["tail_sigma"],
        contrast: m["contrast"],
        gamma: m["gamma"],
        peak: m["peak"],
        ambient: m["ambient"],
    }
}

/// Worst relative error of `got` sampled every `stride` pixels against `want`.
fn worst(got: &[f32], want: &[f64], stride: usize, what: &str) -> f64 {
    let mut samples = Vec::new();
    for y in (0..H).step_by(stride) {
        for x in (0..W).step_by(stride) {
            samples.push(f64::from(got[y * W + x]));
        }
    }
    assert_eq!(samples.len(), want.len(), "{what}: sample count");
    let err = samples.iter().zip(want).map(|(g, w)| (g - w).abs() / w.abs().max(FLOOR)).fold(0.0, f64::max);
    eprintln!("{what}: worst relative error {err:.2e}");
    assert!(err <= REL, "{what}: {err}");
    err
}

fn close(a: f64, b: f64, what: &str) {
    let err = (a - b).abs() / b.abs().max(FLOOR);
    assert!(err <= REL, "{what}: {a} vs {b}");
}

#[test]
fn weights_match() {
    let v = Vectors::load();
    for (name, zone_px) in [("x", 160), ("y", 135)] {
        let shape = v
            .raw(&format!("weights_{name}"), "shape")
            .split_whitespace()
            .map(|t| t.parse::<f64>().unwrap())
            .collect::<Vec<_>>();
        let (samples, zones) = (shape[0] as usize, shape[1] as usize);
        let rows: Vec<usize> =
            v.raw(&format!("weights_{name}"), "rows").split_whitespace().map(|t| t.parse().unwrap()).collect();
        let want = v.floats(&format!("weights_{name}"), "values");
        let w = weights(samples, zones, zone_px, shape[3]);
        for (i, &r) in rows.iter().enumerate() {
            for z in 0..zones {
                let (g, e) = (f64::from(w[r * zones + z]), want[i * zones + z]);
                assert!((g - e).abs() <= 1e-6 + 1e-5 * e, "{name} row {r} zone {z}: {g} vs {e}");
            }
        }
    }
}

fn comp_of(v: &Vectors, case: &str) -> Comp {
    match v.raw(case, "comp") {
        "none" => Comp::None,
        "zones" => Comp::Zones,
        text => Comp::Model(optics_of(text.trim_start_matches("model "))),
    }
}

#[test]
fn luminance_maps_and_metrics_match_python() {
    let v = Vectors::load();
    let cases: Vec<String> =
        v.1.iter()
            .filter(|c| v.0.contains_key(&((*c).clone(), "duty".to_string())) && !c.starts_with("vlum"))
            .cloned()
            .collect();
    assert_eq!(cases.len(), 9);
    for case in &cases {
        let frame = patterns::still(v.raw(case, "still")).unwrap();
        let duty = Grid::from_vec(24, 16, v.raw(case, "duty").split_whitespace().map(|t| t.parse().unwrap()).collect())
            .unwrap();
        let (optics, comp) = (optics_of(v.raw(case, "optics")), comp_of(&v, case));
        let max_gain = v.raw(case, "max_gain").parse::<f64>().unwrap() as f32;
        let lf = LumFrame::new(frame);
        let (lum, clipped) = render(&lf, &duty, &optics, comp, max_gain);
        worst(&lum, &v.floats(case, "lum"), 4, &format!("{case} lum"));
        worst(&backlight(&duty, &optics), &v.floats(case, "light"), 8, &format!("{case} light"));
        worst(&lf.target(&optics), &v.floats(case, "target"), 8, &format!("{case} target"));
        close(lum.iter().map(|&x| f64::from(x)).sum(), v.one(case, "lum_sum"), &format!("{case} lum_sum"));
        close(clipped, v.one(case, "clipped"), &format!("{case} clipped"));
        // Integer facts are exact.
        assert_eq!(lf.black().iter().filter(|&&b| b).count() as f64, v.one(case, "black_count"), "{case} black");
        assert_eq!(lf.top().iter().filter(|&&b| b).count() as f64, v.one(case, "top_count"), "{case} top");
        assert_eq!(lf.distance().iter().sum::<usize>() as f64, v.one(case, "distance_sum"), "{case} distance sum");
        let far =
            lf.black().iter().zip(lf.distance()).filter(|(b, _)| **b).map(|(_, d)| *d).max().map_or(-1.0, |d| d as f64);
        assert_eq!(far, v.one(case, "distance_max_black"), "{case} distance max");
        let m = still_metrics(&lf, &duty, &optics, comp, None, max_gain);
        let want = kv(v.raw(case, "metrics"));
        close(m.highlight_nits, want["highlight_nits"], &format!("{case} highlight"));
        close(m.power, want["power"], &format!("{case} power"));
        close(m.pq_error, want["pq_error"], &format!("{case} pq_error"));
        close(m.clipped, want["clipped"], &format!("{case} clipped metric"));
        if let Some(h) = m.halo {
            close(h.max_nits, want["halo_max_nits"], &format!("{case} halo max"));
            assert_eq!(h.radius_px as f64, want["halo_radius_px"], "{case} halo radius");
            close(h.glow_area, want["glow_area"], &format!("{case} glow area"));
            close(h.black_far_nits, want["black_far_nits"], &format!("{case} black far"));
        } else {
            assert!(!want.contains_key("halo_max_nits"), "{case}: Python has a halo");
        }
    }
}
