//! `mstar_native._core` FALD functions: the shared `fald-core` crate for the simulator in `simulators/fald_sim`.
//!
//! Zone maps cross the boundary as `bytes`: statistics in as one `u8` per zone (row-major), LED duty out as one
//! little-endian `u16` per zone. The grid is `(cols, rows)`, by default the Dell's 24 x 16 (384 zones). Curve tables are 256 little-endian `u16` (512 bytes). The settings are a `dict` with
//! the field names of the Python `Params` (absent keys keep the default; unknown keys are a `ValueError`).
//! The Python reference is `fald_sim/algorithm.py`; `fald_sim/core.py` is the switch.

use fald_core::patterns::{STILL_NAMES, still};
use fald_core::scene::Scene;
use fald_core::{Dimmer, Firmware, Grid, Layout, scenarios, video};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};

use super::with_bytes;

mod params;
use params::{bad, params, table};

fn curves(list: Option<Vec<Option<Vec<u8>>>>) -> PyResult<Vec<Option<Vec<i64>>>> {
    list.unwrap_or_default()
        .into_iter()
        .map(|t| t.map(|b| table(&b)).transpose())
        .collect()
}

fn dimmer(
    p: Option<&Bound<'_, PyDict>>,
    input: Option<Vec<Option<Vec<u8>>>>,
    output: Option<Vec<Option<Vec<u8>>>>,
) -> PyResult<Dimmer> {
    let fw = Firmware {
        input_curves: curves(input)?,
        output_curves: curves(output)?,
    };
    Ok(Dimmer::new(fw, params(p)?))
}

fn layout(cols: usize, rows: usize) -> PyResult<Layout> {
    Layout::new(cols, rows).ok_or_else(|| {
        bad(format!(
            "zones must be 1..128 across and 1..72 down, got {cols}x{rows}"
        ))
    })
}

fn zone_map(raw: &[u8], what: &str, grid: Layout) -> PyResult<Grid> {
    let data = raw.iter().map(|&b| i64::from(b)).collect();
    Grid::from_vec(grid.cols(), grid.rows(), data).ok_or_else(|| {
        bad(format!(
            "{what} must be {} bytes ({} x {} zones), got {}",
            grid.zones(),
            grid.rows(),
            grid.cols(),
            raw.len()
        ))
    })
}

fn duty_bytes(g: &Grid) -> Vec<u8> {
    g.data()
        .iter()
        .flat_map(|&v| u16::try_from(v).unwrap_or(u16::MAX).to_le_bytes())
        .collect()
}

/// One dimmer: settings, curve tables and the temporal filter state; call `step` once per frame.
#[pyclass(name = "Dimmer", module = "mstar_native._core")]
struct PyDimmer {
    inner: Dimmer,
    grid: Layout,
}

#[pymethods]
impl PyDimmer {
    #[new]
    #[pyo3(signature = (params=None, input_curves=None, output_curves=None, cols=24, rows=16))]
    fn new(
        params: Option<&Bound<'_, PyDict>>,
        input_curves: Option<Vec<Option<Vec<u8>>>>,
        output_curves: Option<Vec<Option<Vec<u8>>>>,
        cols: usize,
        rows: usize,
    ) -> PyResult<Self> {
        Ok(Self {
            inner: dimmer(params, input_curves, output_curves)?,
            grid: layout(cols, rows)?,
        })
    }

    /// One output frame from per-zone average and maximum (one byte per zone each): `(duty, status)`.
    fn step<'py>(
        &mut self,
        py: Python<'py>,
        avg: &Bound<'py, PyAny>,
        peak: &Bound<'py, PyAny>,
    ) -> PyResult<(Bound<'py, PyBytes>, i64)> {
        let a = with_bytes(avg, |d| zone_map(d, "avg", self.grid))??;
        let m = with_bytes(peak, |d| zone_map(d, "peak", self.grid))??;
        let (duty, status) = self.inner.frame(&a, &m);
        Ok((PyBytes::new(py, &duty_bytes(&duty)), status))
    }

    /// The result for a still picture (the temporal filter converged): `(duty, status)`.
    fn steady<'py>(
        &self,
        py: Python<'py>,
        avg: &Bound<'py, PyAny>,
        peak: &Bound<'py, PyAny>,
    ) -> PyResult<(Bound<'py, PyBytes>, i64)> {
        let a = with_bytes(avg, |d| zone_map(d, "avg", self.grid))??;
        let m = with_bytes(peak, |d| zone_map(d, "peak", self.grid))??;
        let (duty, status) = self.inner.steady(&a, &m);
        Ok((PyBytes::new(py, &duty_bytes(&duty)), status))
    }
}

fn lookup(name: &str) -> Option<Scene> {
    if let Some(n) = name.strip_prefix("scn_") {
        scenarios::scene(n)
    } else if let Some(n) = name.strip_prefix("vid_") {
        video::scene(n)
    } else if let Some(n) = name.strip_prefix("still_") {
        still(n).map(|f| Scene::bare(1, Box::new(move |_| f.clone())))
    } else {
        None
    }
}

fn find(name: &str) -> PyResult<Scene> {
    lookup(name).ok_or_else(|| bad(format!("unknown scene {name:?} (see scene_names())")))
}

/// The 27 scene names: `still_*` (8), `scn_*` (10), `vid_*` (9).
#[pyfunction]
fn scene_names() -> Vec<String> {
    let mut v: Vec<String> = STILL_NAMES.iter().map(|n| format!("still_{n}")).collect();
    v.extend(scenarios::NAMES.iter().map(|n| format!("scn_{n}")));
    v.extend(video::NAMES.iter().map(|n| format!("vid_{n}")));
    v
}

/// `(frames, lead_in)` of a scene: `lead_in` copies of frame 0 are fed first, then every frame.
#[pyfunction]
fn scene_info(name: &str) -> PyResult<(usize, usize)> {
    find(name).map(|s| (s.len, s.lead_in))
}

/// Pixel checksums `(sum, position-weighted sum)` of frames `indices` of a scene.
#[pyfunction]
fn scene_checksums(py: Python<'_>, name: &str, indices: Vec<usize>) -> PyResult<Vec<(u64, u64)>> {
    let len = find(name)?.len;
    if let Some(i) = indices.iter().find(|&&i| i >= len) {
        return Err(bad(format!("frame {i} is outside {name} ({len} frames)")));
    }
    let name = name.to_owned();
    Ok(py.detach(move || {
        let scene = lookup(&name);
        indices
            .iter()
            .filter_map(|&i| scene.as_ref().map(|s| s.frame(i).checksum()))
            .collect()
    }))
}

/// Run a whole scene through a fresh `Dimmer`: `(lead_in, frames, duty, status)`. `duty` is `(lead_in + frames) * zones`
/// little-endian `u16`, `status` one byte per fed frame. The GIL is released while it runs.
#[pyfunction]
#[pyo3(signature = (name, params=None, input_curves=None, output_curves=None, cols=24, rows=16))]
fn run_scene<'py>(
    py: Python<'py>,
    name: &str,
    params: Option<&Bound<'py, PyDict>>,
    input_curves: Option<Vec<Option<Vec<u8>>>>,
    output_curves: Option<Vec<Option<Vec<u8>>>>,
    cols: usize,
    rows: usize,
) -> PyResult<(usize, usize, Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
    let grid = layout(cols, rows)?;
    let mut d = dimmer(params, input_curves, output_curves)?;
    let owned = name.to_owned();
    let run = py.detach(move || {
        let scene = lookup(&owned)?;
        let (mut duty, mut status) = (Vec::new(), Vec::new());
        let mut feed = |stats: &(Grid, Grid), d: &mut Dimmer| {
            let (g, s) = d.frame(&stats.0, &stats.1);
            duty.extend(duty_bytes(&g));
            status.push(u8::try_from(s).unwrap_or(u8::MAX));
        };
        let first = scene.frame(0).block_stats_on(grid);
        for _ in 0..scene.lead_in {
            feed(&first, &mut d);
        }
        for i in 0..scene.len {
            feed(&scene.frame(i).block_stats_on(grid), &mut d);
        }
        Some((scene.lead_in, scene.len, duty, status))
    });
    let (lead_in, len, duty, status) =
        run.ok_or_else(|| bad(format!("unknown scene {name:?} (see scene_names())")))?;
    Ok((
        lead_in,
        len,
        PyBytes::new(py, &duty),
        PyBytes::new(py, &status),
    ))
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("GRIDS", true)?; // this build takes a zone grid
    m.add_class::<PyDimmer>()?;
    m.add_function(wrap_pyfunction!(scene_names, m)?)?;
    m.add_function(wrap_pyfunction!(scene_info, m)?)?;
    m.add_function(wrap_pyfunction!(scene_checksums, m)?)?;
    m.add_function(wrap_pyfunction!(run_scene, m)?)?;
    Ok(())
}
