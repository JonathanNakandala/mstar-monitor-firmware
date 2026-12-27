//! The runner's text protocol: writing the per-shard input and parsing the output and settings lines.

use std::collections::BTreeMap;
use std::fmt::Write as _;

use fald_core::{Curve, Grid, Params, Spatial};

use super::{Case, Run};

pub(super) fn numbers(text: &str) -> Vec<i64> {
    text.split_whitespace().filter_map(|t| t.parse().ok()).collect()
}

pub(super) fn parse_params(line: &str, curve: Vec<i64>) -> Params {
    let kv: BTreeMap<&str, i64> = line
        .split_whitespace()
        .filter_map(|t| t.split_once('='))
        .filter_map(|(k, v)| Some((k, v.parse().ok()?)))
        .collect();
    let g = |k: &str| kv.get(k).copied().unwrap_or(0);
    Params {
        blend: g("blend"),
        output_curve: Curve::Table(curve),
        weights: [g("w0"), g("w1"), g("w2"), g("w3"), g("w4")],
        spatial: if g("blur") == 1 { Spatial::Blur } else { Spatial::Rings },
        up: g("up"),
        down: g("down"),
        low_th: g("low_th"),
        high_th: g("high_th"),
        per_zone: g("per_zone") == 1,
        max_speed: g("max_speed"),
        strength: g("strength"),
        min_clamp: g("min_clamp"),
        global_strength: g("global_strength"),
        level16: g("level16"),
        budget: g("budget"),
        ..Params::default()
    }
}

pub(super) fn field(grid: &Grid) -> String {
    grid.data().iter().map(i64::to_string).collect::<Vec<_>>().join(" ")
}

/// The input text of each shard: scenes are dealt out, longest first, to the least loaded shard.
pub(super) fn shard_inputs(cases: &[Case], shards: usize) -> Vec<String> {
    let mut scenes: Vec<(&str, Vec<&Case>)> = Vec::new();
    for c in cases {
        match scenes.last_mut() {
            Some((n, v)) if *n == c.scene => v.push(c),
            _ => scenes.push((&c.scene, vec![c])),
        }
    }
    scenes.sort_by_key(|(_, v)| std::cmp::Reverse(v.len()));
    let (mut texts, mut load) = (vec![String::new(); shards], vec![0_usize; shards]);
    for (_, v) in &scenes {
        let k = (0..shards).min_by_key(|&k| load[k]).unwrap_or(0);
        load[k] += v.len();
        for c in v {
            let _ = writeln!(texts[k], "{}\t{}\t{}\t{}", c.scene, c.index, field(&c.avg), field(&c.peak));
        }
    }
    texts
}

pub(super) fn key_values(text: &str) -> BTreeMap<&str, f64> {
    text.split_whitespace().filter_map(|t| t.split_once('=')).filter_map(|(k, v)| Some((k, v.parse().ok()?))).collect()
}

/// One shard's output file: its params line, curve, frames and summary (updates, seconds, per second, instructions).
pub(super) fn parse_output(text: &str, run: &mut Run) -> (String, Vec<i64>, [f64; 4]) {
    let (mut params, mut curve, mut summary) = (String::new(), Vec::new(), [0.0; 4]);
    for line in text.lines() {
        let mut part = line.split('\t');
        match part.next() {
            Some("params") => params = part.next().unwrap_or("").to_string(),
            Some("curve") => curve = numbers(part.next().unwrap_or("")),
            Some("frame") => {
                let (scene, index) =
                    (part.next().unwrap_or("").to_string(), part.next().and_then(|t| t.parse().ok()).unwrap_or(0));
                run.frames.insert((scene, index), part.map(numbers).collect());
            }
            Some("summary") => {
                let kv = key_values(part.next().unwrap_or(""));
                summary = ["updates", "seconds", "per_second", "instructions_per_update"]
                    .map(|k| kv.get(k).copied().unwrap_or(0.0));
            }
            _ => {}
        }
    }
    (params, curve, summary)
}
