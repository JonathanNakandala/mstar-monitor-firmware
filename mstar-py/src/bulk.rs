//! `mstar_native._core`: the `mstar-bulk` loops for `mstarfw` (menu font search, bitmap pixels, shared byte runs).

use mstar_bulk::{font, pixels, runs};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

/// `(t1 offset, word stream offset, entries)`.
#[pyfunction]
fn bulk_find_prop_font(
    py: Python<'_>,
    app: &[u8],
    min_glyphs: usize,
) -> Option<(usize, usize, usize)> {
    py.detach(|| font::find(app, min_glyphs))
        .map(|f| (f.t1_at, f.w_at, f.count))
}

fn format(fmt: u8) -> PyResult<pixels::Format> {
    pixels::Format::from_byte(fmt).ok_or_else(|| PyValueError::new_err("bitmap format"))
}

#[pyfunction]
fn bulk_pixels_rgba<'py>(py: Python<'py>, fmt: u8, data: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    let fmt = format(fmt)?;
    let out = py.detach(|| pixels::to_rgba(fmt, data));
    Ok(PyBytes::new(py, &out))
}

#[pyfunction]
fn bulk_from_rgba<'py>(py: Python<'py>, fmt: u8, rgba: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    let fmt = format(fmt)?;
    let out = py.detach(|| pixels::from_rgba(fmt, rgba));
    Ok(PyBytes::new(py, &out))
}

/// `(offset in a, offset in b, length)` of each run.
#[pyfunction]
fn bulk_shared_runs(
    py: Python<'_>,
    a: &[u8],
    b: &[u8],
    min_run: usize,
) -> Vec<(usize, usize, usize)> {
    py.detach(|| runs::shared(a, b, min_run))
        .into_iter()
        .map(|r| (r.a, r.b, r.len))
        .collect()
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(bulk_find_prop_font, m)?)?;
    m.add_function(wrap_pyfunction!(bulk_pixels_rgba, m)?)?;
    m.add_function(wrap_pyfunction!(bulk_from_rgba, m)?)?;
    m.add_function(wrap_pyfunction!(bulk_shared_runs, m)?)?;
    Ok(())
}
