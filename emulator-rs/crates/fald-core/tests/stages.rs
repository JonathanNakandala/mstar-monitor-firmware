//! Every stage against the Python model on the golden vectors; integers must be equal exactly.
#![allow(clippy::indexing_slicing, clippy::unwrap_used)] // test helpers
mod common;

use common::{Vectors, firmware, grid, grids, params};
use fald_core::stages::{
    apply_curve, apply_strength, blend, brightness_level16, clamp_weights, led_byte, led_copy, led_duty, spatial_blur,
    spatial_rings,
};
use fald_core::{Dimmer, Grid, Params, TemporalFilter};

fn v() -> Vectors {
    Vectors::load(include_str!("../vectors/stages.tsv"))
}

fn w5(d: &[i64]) -> [i64; 5] {
    [d[0], d[1], d[2], d[3], d[4]]
}

#[test]
fn blend_matches() {
    let v = v();
    let cases = v.with_prefix("blend");
    assert_eq!(cases.len(), 9);
    for c in cases {
        let out = blend(&grid(&v.ints(&c, "avg")), &grid(&v.ints(&c, "peak")), v.one(&c, "a"));
        assert_eq!(out.data(), v.ints(&c, "out"), "{c}");
    }
}

#[test]
fn curve_matches() {
    let v = v();
    for c in v.with_prefix("curve") {
        let table = match c.chars().last() {
            Some('A') => Some(v.ints("tables", "A")),
            Some('B') => Some(v.ints("tables", "B")),
            _ => None,
        };
        let out = apply_curve(&grid(&v.ints(&c, "in")), table.as_deref());
        assert_eq!(out.data(), v.ints(&c, "out"), "{c}");
    }
}

#[test]
fn weights_and_blur_match() {
    let v = v();
    for c in v.with_prefix("clampw") {
        assert_eq!(clamp_weights(&w5(&v.ints(&c, "in"))).to_vec(), v.ints(&c, "out"), "{c}");
    }
    let blurs = v.with_prefix("blur");
    assert_eq!(blurs.len(), 8 * 5);
    for c in blurs {
        let out = spatial_blur(&grid(&v.ints(&c, "in")), &w5(&v.ints(&c, "w")));
        assert_eq!(out.data(), v.ints(&c, "out"), "{c}");
    }
}

#[test]
fn rings_match() {
    let v = v();
    let cases = v.with_prefix("rings");
    assert_eq!(cases.len(), 5 * 5);
    for c in cases {
        let out = spatial_rings(&grid(&v.ints(&c, "in")), &w5(&v.ints(&c, "w")));
        assert_eq!(out.data(), v.ints(&c, "out"), "{c}");
    }
}

#[test]
fn rings_are_square() {
    // One lit zone, ring 1 only: the diagonal neighbours get the same level as the straight ones.
    let lit = Grid::from_fn(5, 5, |x, y| if (x, y) == (2, 2) { 1000 << 8 } else { 0 });
    let out = spatial_rings(&lit, &[1, 255, 255, 255, 255]);
    assert_eq!((out.at(1, 1), out.at(2, 1), out.at(0, 0)), (999 << 8, 999 << 8, 0));
    // Ring 2 is the edge of the 5 x 5 square, corners included.
    let out = spatial_rings(&lit, &[255, 2, 255, 255, 255]);
    assert_eq!((out.at(0, 0), out.at(0, 1), out.at(1, 1)), (998 << 8, 998 << 8, 0));
}

#[test]
fn the_flat_flag_replaces_every_zone() {
    let v = v();
    for c in v.with_prefix("flat") {
        let gs = v.one(&c, "args");
        let out = led_copy(&grid(&v.ints(&c, "in")), gs, true);
        assert_eq!(out.data(), v.ints(&c, "out"), "{c}");
    }
    assert_eq!(v.with_prefix("flat").len(), 3);
}

#[test]
fn a_power_limited_frame_reports_only_whether_a_zone_is_still_high() {
    let p = Params::default();
    let full = Grid::new(24, 16, 0xFFFF);
    assert_eq!(led_duty(&full, &p).1, 0);
    let mut some = Grid::from_fn(24, 16, |x, _| if x < 9 { 0xFFFF } else { 0 });
    let (duty, status) = led_duty(&some, &p);
    assert_eq!((duty.max(), status), (1320, 0));
    some = Grid::from_fn(24, 16, |x, _| if x < 8 { 0xFFFF } else { 0 });
    let (duty, status) = led_duty(&some, &p);
    assert_eq!((duty.max(), status), (1485, 1));
}

#[test]
fn strength_matches() {
    let v = v();
    for c in v.with_prefix("strength") {
        let a = v.ints(&c, "args");
        let out = apply_strength(&grid(&v.ints(&c, "in")), a[0], a[1]);
        assert_eq!(out.data(), v.ints(&c, "out"), "{c}");
    }
}

#[test]
fn led_stages_match() {
    let v = v();
    for c in v.with_prefix("duty") {
        let a = v.ints(&c, "args");
        let p = Params { global_strength: a[0], level16: a[1], budget: a[2], ..Params::default() };
        let leds = led_copy(&grid(&v.ints(&c, "in")), p.global_strength, p.flat);
        assert_eq!(leds.data(), v.ints(&c, "leds"), "{c}");
        let (duty, status) = led_duty(&leds, &p);
        assert_eq!(duty.data(), v.ints(&c, "duty"), "{c}");
        assert_eq!(status, v.one(&c, "status"), "{c}");
        assert_eq!(led_byte(&duty).data(), v.ints(&c, "byte"), "{c}");
    }
    let args = v.ints("level16", "args");
    let want = v.ints("level16", "out");
    for (a, w) in args.chunks(3).zip(want) {
        assert_eq!(brightness_level16(a[0], a[1], a[2]), w);
    }
}

#[test]
fn temporal_filter_matches() {
    let v = v();
    let cases = v.with_prefix("temporal_");
    assert_eq!(cases.len(), 8);
    for c in cases {
        let p = params(v.raw(&c, "params"));
        let mut f = TemporalFilter::new();
        let (input, want, means) = (grids(&v.ints(&c, "in")), grids(&v.ints(&c, "out")), v.ints(&c, "mean"));
        for (i, z) in input.iter().enumerate() {
            assert_eq!(f.step(z, &p), want[i], "{c} step {i}");
            assert_eq!(f.mean(), means[i], "{c} mean {i}");
        }
        let (mut g, on, off) = (TemporalFilter::new(), Grid::new(24, 16, 0xFF00), Grid::new(24, 16, 0));
        let mut trace: Vec<i64> = (0..40).map(|_| g.step(&on, &p).at(0, 0)).collect();
        trace.extend((0..40).map(|_| g.step(&off, &p).at(0, 0)));
        assert_eq!(trace, v.ints(&c, "trace"), "{c} trace");
    }
}

#[test]
fn dimmer_matches() {
    let v = v();
    let fw = firmware(&v);
    let cases = v.with_prefix("dimmer_");
    assert_eq!(cases.len(), 5);
    for c in cases {
        let p = params(v.raw(&c, "params"));
        let (mut d, still) = (Dimmer::new(fw.clone(), p.clone()), Dimmer::new(fw.clone(), p));
        let (avg, max) = (grids(&v.ints(&c, "avg")), grids(&v.ints(&c, "max")));
        let (duty, status, steady) = (grids(&v.ints(&c, "duty")), v.ints(&c, "status"), grids(&v.ints(&c, "steady")));
        for i in 0..avg.len() {
            let (got, st) = d.frame(&avg[i], &max[i]);
            assert_eq!((&got, st), (&duty[i], status[i]), "{c} frame {i}");
            assert_eq!(still.steady(&avg[i], &max[i]).0, steady[i], "{c} steady {i}");
        }
    }
}
