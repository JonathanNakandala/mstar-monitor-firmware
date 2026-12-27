//! Metrics against the Python model: f64 results within 1e-4 relative.
#![allow(clippy::indexing_slicing, clippy::unwrap_used)] // test helpers
mod common;

use common::Vectors;
use fald_core::metrics::{
    FrameInputs, aggregate, flicker_swing, frame_row, halo_summary, moving_summary, percentile, pq, step_times,
};
use std::collections::BTreeMap;

fn v() -> Vectors {
    Vectors::load(include_str!("../vectors/metrics.tsv"))
}

fn close(got: f64, want: f64, what: &str) {
    let tol = 1e-4 * want.abs().max(1e-12);
    assert!((got - want).abs() <= tol, "{what}: got {got}, want {want}");
}

fn close_all(got: &[f64], want: &[f64], what: &str) {
    assert_eq!(got.len(), want.len(), "{what} length");
    for (i, (g, w)) in got.iter().zip(want).enumerate() {
        close(*g, *w, &format!("{what}[{i}]"));
    }
}

fn row_map(text: &str) -> BTreeMap<String, f64> {
    text.split_whitespace()
        .map(|kv| kv.split_once('=').unwrap())
        .map(|(k, v)| (k.to_string(), v.parse().unwrap()))
        .collect()
}

fn check_row(got: &BTreeMap<&'static str, f64>, want: &BTreeMap<String, f64>, what: &str) {
    let keys: Vec<&str> = got.keys().copied().collect();
    let wkeys: Vec<&str> = want.keys().map(String::as_str).collect();
    assert_eq!(keys, wkeys, "{what} keys");
    for (k, g) in got {
        close(*g, want[*k], &format!("{what}.{k}"));
    }
}

#[test]
fn pq_and_percentile() {
    let v = v();
    let nits = v.floats("pq", "in");
    close_all(&nits.iter().map(|&n| pq(n)).collect::<Vec<_>>(), &v.floats("pq", "out"), "pq");
    let (data, qs) = (v.floats("percentile", "in"), v.floats("percentile", "q"));
    let got: Vec<f64> = qs.iter().map(|&q| percentile(&data, q)).collect();
    close_all(&got, &v.floats("percentile", "out"), "percentile");
}

#[test]
fn step_and_moving_and_flicker() {
    let v = v();
    for c in ["step_a", "step_b", "step_c"] {
        let args = v.ints(c, "args");
        let (r, f) = step_times(&v.floats(c, "series"), args[0] as usize, args[1] as usize);
        close_all(&[r, f], &v.floats(c, "out"), c);
    }
    for c in ["moving_a", "moving_b"] {
        let m = moving_summary(&v.floats(c, "means"), &v.floats(c, "still"), &v.floats(c, "trail"));
        let got =
            [m.moving_nits, m.moving_vs_still, m.pumping, m.still_position_ripple, m.max_frame_jump, m.trail_nits];
        close_all(&got, &v.floats(c, "out"), c);
    }
    close(flicker_swing(&v.floats("flicker", "in")), v.floats("flicker", "out")[0], "flicker");
    let (p999, glow) = halo_summary(&v.floats("halo", "in"));
    close_all(&[p999, glow], &v.floats("halo", "out"), "halo");
}

#[test]
fn frame_rows_and_aggregate() {
    let v = v();
    let mut rows = Vec::new();
    for c in ["frame_black", "frame_dim", "frame_bright"] {
        let (lum, lin, target) = (v.floats(c, "lum"), v.floats(c, "lin"), v.floats(c, "target"));
        let (code, steady) = (v.floats(c, "code_pq"), v.floats(c, "steady"));
        let (prev_lin, prev_pq, duty) = (v.floats(c, "prev_lin"), v.floats(c, "prev_pq"), v.floats(c, "duty"));
        let f = FrameInputs {
            lum: &lum,
            lin: &lin,
            target: &target,
            code_pq: &code,
            steady_pq: &steady,
            prev_lin: &prev_lin,
            prev_pq: &prev_pq,
            duty_sum: duty[0],
            duty_len: duty[1] as usize,
        };
        let row = frame_row(&f);
        check_row(&row, &row_map(v.raw(c, "row")), c);
        rows.push(row);
    }
    check_row(&aggregate(&rows), &row_map(v.raw("aggregate", "out")), "aggregate");
}
