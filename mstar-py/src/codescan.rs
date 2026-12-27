//! `mstar_native._core.code_scan`: the `mstar-codescan` crate for `mstarfw.image.codescan`.
//!
//! The lists come back as `bytes` of native-endian `u32`, a fixed number per row, so that a whole application costs a
//! handful of Python objects.

use mstar_codescan::{RefKind, StartKind, scan};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};

fn rows<'py, const N: usize>(
    py: Python<'py>,
    rows: impl Iterator<Item = [usize; N]>,
) -> Bound<'py, PyBytes> {
    let bytes: Vec<u8> = rows
        .flatten()
        .flat_map(|v| (v as u32).to_ne_bytes())
        .collect();
    PyBytes::new(py, &bytes)
}

/// Code areas, function starts, calls, built addresses, pointers, texts and the load-address check of an application.
///
/// `closed` lists the `(start, end)` spans that are not read. Rows: `areas` start, end, reached; `starts` start, end, kind
/// (0 called, 1 pointer, 2 guess), stack set-up; `calls` from, to, is a jump; `calls_closed` the same for a closed span; `refs` place, address, kind (0 built, 1 read,
/// 2 written); `pointers` place, target, first word of its row; `texts` start, end; `fit` built, texts, hits, best other
/// load address, its hits.
#[pyfunction]
#[pyo3(signature = (app, base, closed), text_signature = "(app, base, closed)")]
fn code_scan<'py>(
    py: Python<'py>,
    app: &Bound<'py, PyBytes>,
    base: u32,
    closed: Vec<(usize, usize)>,
) -> PyResult<Bound<'py, PyDict>> {
    let bytes = app.as_bytes();
    let s = py.detach(|| scan(bytes, base, &closed));
    let out = PyDict::new(py);
    out.set_item(
        "areas",
        rows(py, s.areas.iter().map(|a| [a.start, a.end, a.reached])),
    )?;
    let kind = |k| match k {
        StartKind::Called => 0,
        StartKind::Pointer => 1,
        StartKind::Guess => 2,
    };
    out.set_item(
        "starts",
        rows(
            py,
            s.starts
                .iter()
                .map(|f| [f.at, f.end, kind(f.kind), usize::from(f.stack)]),
        ),
    )?;
    out.set_item(
        "calls",
        rows(
            py,
            s.calls.iter().map(|c| [c.from, c.to, usize::from(c.jump)]),
        ),
    )?;
    out.set_item("calls_outside", s.calls_outside)?;
    out.set_item(
        "calls_closed",
        rows(
            py,
            s.calls_closed
                .iter()
                .map(|c| [c.from, c.to, usize::from(c.jump)]),
        ),
    )?;
    let kind = |k| match k {
        RefKind::Built => 0,
        RefKind::Read => 1,
        RefKind::Write => 2,
    };
    out.set_item(
        "refs",
        rows(
            py,
            s.refs
                .iter()
                .map(|r| [r.at, r.value as usize, kind(r.kind)]),
        ),
    )?;
    out.set_item(
        "pointers",
        rows(py, s.pointers.iter().map(|p| [p.at, p.to, p.table])),
    )?;
    out.set_item("texts", rows(py, s.texts.iter().map(|t| [t.start, t.end])))?;
    let f = s.fit;
    out.set_item("fit", (f.built, f.texts, f.given, f.other, f.other_hits))?;
    Ok(out)
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(code_scan, m)?)
}
