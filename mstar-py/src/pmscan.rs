//! `mstar_native._core`: the `mstar-pmscan` byte loops for `mstarfw.image.pmdiscover` and `pmbank`.
//!
//! SEALED: arguments are bank bytes; results are offsets, position masks and counts only.

use mstar_pmscan::{detect, flow, mirror};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

/// Positions and counts of `pmscan_mirror`: `(end, compared, differing offsets, agreeing runs)`.
type Common = (usize, usize, Vec<usize>, Vec<(usize, usize)>);

#[pyfunction]
fn pmscan_windows(
    py: Python<'_>,
    code: &[u8],
    w: usize,
    ones_lo: f64,
    ones_hi: f64,
    close_max: f64,
    dmin: usize,
) -> Vec<usize> {
    let t = detect::Thresholds {
        w,
        ones_lo,
        ones_hi,
        close_max,
        dmin,
    };
    py.detach(|| detect::windows(code, t))
}

#[pyfunction]
fn pmscan_xrefs(py: Python<'_>, code: &[u8]) -> Vec<(usize, u16)> {
    py.detach(|| detect::xrefs(code))
}

fn table<'a>(raw: &'a [u8], name: &str) -> PyResult<&'a [u8; 256]> {
    raw.try_into()
        .map_err(|_| PyValueError::new_err(format!("{name} must be 256 bytes")))
}

#[allow(clippy::too_many_arguments)]
#[pyfunction]
fn pmscan_reachable<'py>(
    py: Python<'py>,
    code: &[u8],
    seeds: Vec<usize>,
    blocked: &[u8],
    limit: usize,
    max_steps: usize,
    lengths: &[u8],
    cond: &[u8],
) -> PyResult<(Bound<'py, PyBytes>, Vec<usize>)> {
    let ops = flow::Opcodes {
        lengths: table(lengths, "lengths")?,
        cond: table(cond, "cond")?,
    };
    if limit > code.len() {
        return Err(PyValueError::new_err("limit is past the end of the code"));
    }
    let (mark, starts) =
        py.detach(|| flow::reachable(code, &seeds, blocked, limit, max_steps, ops));
    Ok((PyBytes::new(py, &mark), starts))
}

#[pyfunction]
fn pmscan_mirror(
    py: Python<'_>,
    w0: &[u8],
    w1: &[u8],
    masked: &[u8],
    n: usize,
    block: usize,
    equal_min: f64,
) -> Common {
    let c = py.detach(|| mirror::scan(w0, w1, masked, n, block, equal_min));
    (c.end, c.compared, c.differing, c.agree)
}

#[allow(clippy::too_many_arguments)]
#[pyfunction]
fn pmscan_released<'py>(
    py: Python<'py>,
    masked: &[u8],
    reached: &[u8],
    stub: &[u8],
    agree: &[u8],
    w0: &[u8],
    w1: &[u8],
    n: usize,
) -> PyResult<Bound<'py, PyBytes>> {
    if n > w1.len() {
        return Err(PyValueError::new_err("n is past the end of the bank"));
    }
    let ok = py.detach(|| mirror::released(masked, reached, stub, agree, w0, w1, n));
    Ok(PyBytes::new(py, &ok))
}

#[pyfunction]
fn pmscan_runs(mark: &[u8], lo: usize, hi: usize, want: u8) -> Vec<(usize, usize)> {
    mirror::runs(mark, lo, hi, want)
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(pmscan_windows, m)?)?;
    m.add_function(wrap_pyfunction!(pmscan_xrefs, m)?)?;
    m.add_function(wrap_pyfunction!(pmscan_reachable, m)?)?;
    m.add_function(wrap_pyfunction!(pmscan_mirror, m)?)?;
    m.add_function(wrap_pyfunction!(pmscan_released, m)?)?;
    m.add_function(wrap_pyfunction!(pmscan_runs, m)?)?;
    Ok(())
}
