//! Other zone grids against the Python model (`vectors/grids.tsv`, written by `simulators/fald_sim/export_fald_grids.py`),
//! to the same tolerance as the Dell's optics vectors. The profiles have their own tests (`profiles.rs`).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::float_cmp)]
#![allow(clippy::cast_precision_loss)]

use std::collections::HashMap;

use fald_core::{Dimmer, Firmware, Grid, Layout, patterns};
use fald_sim::cli::parse;
use fald_sim::lum::{LumFrame, render, still_metrics};
use fald_sim::profile::profile;
use fald_sim::{Comp, Optics};

const REL: f64 = 2e-4;
const FLOOR: f64 = 1e-3;

fn close(got: f64, want: f64, what: &str) {
    let err = (got - want).abs() / want.abs().max(FLOOR);
    assert!(err <= REL, "{what}: {got} vs {want}");
}

#[test]
fn grids_match_python() {
    let text = include_str!("../vectors/grids.tsv");
    let mut cases: Vec<&str> = Vec::new();
    let mut v: HashMap<(&str, &str), &str> = HashMap::new();
    for line in text.lines() {
        let mut it = line.splitn(3, '\t');
        let (c, f) = (it.next().unwrap(), it.next().unwrap());
        if c != "meta" && cases.last() != Some(&c) {
            cases.push(c);
        }
        v.insert((c, f), it.next().unwrap_or(""));
    }
    assert_eq!(cases.len(), 18);
    let ints = |s: &str| -> Vec<i64> { s.split_whitespace().map(|t| t.parse().unwrap()).collect() };
    for c in cases {
        let size = ints(v[&(c, "grid")]);
        let layout = Layout::new(size[0] as usize, size[1] as usize).unwrap();
        let grid = |f: &str| Grid::from_vec(layout.cols(), layout.rows(), ints(v[&(c, f)])).unwrap();
        let mut p = profile(v[&(c, "profile")], "normal").unwrap();
        p.set_layout(layout);
        let frame = patterns::still(v[&(c, "still")]).unwrap();
        let (avg, peak) = frame.block_stats_on(layout);
        assert_eq!((&avg, &peak), (&grid("avg"), &grid("peak")), "{c} statistics");
        let duty = Dimmer::new(Firmware::default(), p.params).steady(&avg, &peak).0;
        assert_eq!(duty, grid("duty"), "{c} duty");
        let lf = LumFrame::new(frame);
        let optics = Optics::default();
        let (lum, _) = render(&lf, &duty, &optics, Comp::None, f32::INFINITY);
        let want: Vec<f64> = v[&(c, "lum")].split_whitespace().map(|t| t.parse().unwrap()).collect();
        let got: Vec<f64> = (0..432)
            .step_by(16)
            .flat_map(|y| (0..768).step_by(16).map(move |x| y * 768 + x))
            .map(|i| f64::from(lum[i]))
            .collect();
        assert_eq!(got.len(), want.len(), "{c} samples");
        for (g, w) in got.iter().zip(&want) {
            close(*g, *w, &format!("{c} lum"));
        }
        let m = still_metrics(&lf, &duty, &optics, Comp::None, None, f32::INFINITY);
        let metrics: HashMap<&str, f64> = v[&(c, "metrics")]
            .split_whitespace()
            .filter_map(|t| t.split_once('='))
            .map(|(k, x)| (k, x.parse().unwrap()))
            .collect();
        close(m.highlight_nits, metrics["highlight_nits"], &format!("{c} highlight"));
        close(m.power, metrics["power"], &format!("{c} power"));
        close(m.pq_error, metrics["pq_error"], &format!("{c} pq_error"));
        if let Some(h) = m.halo {
            close(h.max_nits, metrics["halo_max_nits"], &format!("{c} halo"));
            assert_eq!(h.radius_px as f64, metrics["halo_radius_px"], "{c} radius");
            close(h.glow_area, metrics["glow_area"], &format!("{c} glow"));
        }
    }
}

fn args(text: &str) -> Vec<String> {
    text.split_whitespace().map(str::to_string).collect()
}

#[test]
fn command_line_options() {
    let run = parse(&args("--scene still_dot20 --out o --zones 64x36 --mode vivid --up 100 --sigma-px 90")).unwrap();
    assert_eq!(run.config.layout, Layout::new(64, 36).unwrap());
    assert_eq!((run.config.params.blend, run.config.params.up, run.config.params.budget), (8, 100, 1_140_480));
    assert!((run.config.optics.sigma - 1.5).abs() < 1e-12 && run.describe.contains("assumed"));
    let ktc = parse(&args("--scene still_dot20 --out o --profile ktc_gp27u")).unwrap();
    assert_eq!((ktc.config.layout.zones(), ktc.config.params.budget), (576, 285_120));
    let free = parse(&args("--scene s --out o --power-limit 1 --zones 8x1")).unwrap();
    assert_eq!(free.config.params.budget, 12_800);
    for bad in [
        "--scene s --out o --zones 200x1",
        "--scene s --out o --profile x",
        "--scene s --out o --mode x",
        "--scene s --out o --up 256",
        "--scene s --out o --power-limit 0",
        "--scene s --out o --sigma 0",
        "--scene s --out o --peak nan",
        "--out o",
    ] {
        assert!(parse(&args(bad)).is_err(), "{bad}");
    }
}
