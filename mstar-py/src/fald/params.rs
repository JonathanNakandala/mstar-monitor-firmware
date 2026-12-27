//! The settings `dict` and curve tables of `fald.rs`, as `fald-core` types.

use fald_core::{Curve, Params, Spatial};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};

const KEYS: [&str; 17] = [
    "blend",
    "input_curve",
    "output_curve",
    "weights",
    "spatial",
    "up",
    "down",
    "low_th",
    "high_th",
    "per_zone",
    "max_speed",
    "strength",
    "min_clamp",
    "global_strength",
    "level16",
    "budget",
    "flat",
];

pub(super) fn bad(msg: impl Into<String>) -> PyErr {
    PyValueError::new_err(msg.into())
}

pub(super) fn table(raw: &[u8]) -> PyResult<Vec<i64>> {
    if raw.len() != 512 {
        return Err(bad(format!(
            "a curve table is 512 bytes (256 little-endian u16), got {}",
            raw.len()
        )));
    }
    Ok(raw
        .as_chunks::<2>()
        .0
        .iter()
        .map(|c| i64::from(u16::from_le_bytes(*c)))
        .collect())
}

fn curve(v: &Bound<'_, PyAny>) -> PyResult<Curve> {
    if let Ok(b) = v.cast::<PyBytes>() {
        return Ok(Curve::Table(table(b.as_bytes())?));
    }
    Ok(Curve::Index(v.extract()?))
}

fn int(d: &Bound<'_, PyDict>, key: &str, default: i64) -> PyResult<i64> {
    d.get_item(key)?.map_or(Ok(default), |v| v.extract())
}

pub(super) fn params(d: Option<&Bound<'_, PyDict>>) -> PyResult<Params> {
    let mut p = Params::default();
    let Some(d) = d else { return Ok(p) };
    for k in d.keys() {
        let k: String = k.extract()?;
        if !KEYS.contains(&k.as_str()) {
            return Err(bad(format!("unknown parameter {k:?}")));
        }
    }
    p.blend = int(d, "blend", p.blend)?;
    p.up = int(d, "up", p.up)?;
    p.down = int(d, "down", p.down)?;
    p.low_th = int(d, "low_th", p.low_th)?;
    p.high_th = int(d, "high_th", p.high_th)?;
    p.max_speed = int(d, "max_speed", p.max_speed)?;
    p.strength = int(d, "strength", p.strength)?;
    p.min_clamp = int(d, "min_clamp", p.min_clamp)?;
    p.global_strength = int(d, "global_strength", p.global_strength)?;
    p.level16 = int(d, "level16", p.level16)?;
    p.budget = int(d, "budget", p.budget)?;
    if let Some(v) = d.get_item("flat")? {
        p.flat = v.extract()?;
    }
    if let Some(v) = d.get_item("per_zone")? {
        p.per_zone = v.extract()?;
    }
    if let Some(v) = d.get_item("input_curve")? {
        p.input_curve = curve(&v)?;
    }
    if let Some(v) = d.get_item("output_curve")? {
        p.output_curve = curve(&v)?;
    }
    if let Some(v) = d.get_item("weights")? {
        p.weights = v.extract()?;
    }
    if let Some(v) = d.get_item("spatial")? {
        p.spatial = match v.extract::<String>()?.as_str() {
            "blur" => Spatial::Blur,
            "rings" => Spatial::Rings,
            "none" => Spatial::None,
            other => {
                return Err(bad(format!(
                    "spatial must be blur, rings or none, got {other:?}"
                )));
            }
        };
    }
    Ok(p)
}
