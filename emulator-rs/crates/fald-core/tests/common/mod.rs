//! Reader for the golden vector files (`case<TAB>field<TAB>tokens`).
#![allow(dead_code, unreachable_pub)]
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)] // test helpers

use fald_core::{Curve, Firmware, Grid, Params, Spatial};
use std::collections::HashMap;

pub struct Vectors {
    map: HashMap<(String, String), String>,
    pub cases: Vec<String>,
}

impl Vectors {
    pub fn load(text: &str) -> Self {
        let mut map = HashMap::new();
        let mut cases: Vec<String> = Vec::new();
        for line in text.lines() {
            let mut it = line.splitn(3, '\t');
            let (case, field, rest) = (it.next().unwrap(), it.next().unwrap(), it.next().unwrap_or(""));
            if !cases.iter().any(|c| c == case) {
                cases.push(case.to_string());
            }
            map.insert((case.to_string(), field.to_string()), rest.to_string());
        }
        Self { map, cases }
    }

    pub fn raw(&self, case: &str, field: &str) -> &str {
        self.map.get(&(case.to_string(), field.to_string())).unwrap_or_else(|| panic!("missing {case}/{field}"))
    }

    pub fn ints(&self, case: &str, field: &str) -> Vec<i64> {
        self.raw(case, field).split_whitespace().map(|t| t.parse().unwrap()).collect()
    }

    pub fn floats(&self, case: &str, field: &str) -> Vec<f64> {
        self.raw(case, field).split_whitespace().map(|t| t.parse().unwrap()).collect()
    }

    pub fn one(&self, case: &str, field: &str) -> i64 {
        self.ints(case, field)[0]
    }

    /// Cases whose name starts with `prefix`.
    pub fn with_prefix(&self, prefix: &str) -> Vec<String> {
        self.cases.iter().filter(|c| c.starts_with(prefix)).cloned().collect()
    }

    pub fn has(&self, case: &str, field: &str) -> bool {
        self.map.contains_key(&(case.to_string(), field.to_string()))
    }
}

pub fn grid(data: &[i64]) -> Grid {
    Grid::from_vec(24, 16, data.to_vec()).expect("384 cells")
}

pub fn grids(data: &[i64]) -> Vec<Grid> {
    data.chunks(384).map(grid).collect()
}

/// Parse the `key=value` params text written by `params_text`.
pub fn params(text: &str) -> Params {
    let mut p = Params::default();
    for kv in text.split_whitespace() {
        let (k, v) = kv.split_once('=').unwrap();
        let n = || v.parse::<i64>().unwrap();
        match k {
            "blend" => p.blend = n(),
            "in" => p.input_curve = curve(v),
            "out" => p.output_curve = curve(v),
            "weights" => {
                for (slot, t) in p.weights.iter_mut().zip(v.split(',')) {
                    *slot = t.parse().unwrap();
                }
            }
            "spatial" => {
                p.spatial = match v {
                    "blur" => Spatial::Blur,
                    "rings" => Spatial::Rings,
                    _ => Spatial::None,
                }
            }
            "up" => p.up = n(),
            "down" => p.down = n(),
            "low" => p.low_th = n(),
            "high" => p.high_th = n(),
            "per_zone" => p.per_zone = n() != 0,
            "max_speed" => p.max_speed = n(),
            "strength" => p.strength = n(),
            "min_clamp" => p.min_clamp = n(),
            "global" => p.global_strength = n(),
            "level16" => p.level16 = n(),
            "budget" => p.budget = n(),
            "flat" => p.flat = n() != 0,
            other => panic!("unknown param {other}"),
        }
    }
    p
}

fn curve(v: &str) -> Curve {
    match v {
        "tB" => Curve::Table(table_b()),
        _ => Curve::Index(v.trim_start_matches('i').parse().unwrap()),
    }
}

/// The synthetic firmware of the exporter: input slot 1 = table A; output slot 2 = table B, slot 3 = table A.
pub fn firmware(v: &Vectors) -> Firmware {
    let a = v.ints("firmware", "in1");
    let b = v.ints("firmware", "out2");
    let c = v.ints("firmware", "out3");
    let mut input = vec![None; 16];
    input[1] = Some(a);
    let mut output = vec![None; 16];
    output[2] = Some(b);
    output[3] = Some(c);
    Firmware { input_curves: input, output_curves: output }
}

fn table_b() -> Vec<i64> {
    (0..256).map(|i| i * 7 % 251).collect()
}
