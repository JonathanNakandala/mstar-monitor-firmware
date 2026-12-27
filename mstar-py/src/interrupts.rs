//! `mstar_native._core.code_interrupts`: the interrupt handler finder of `mstar-codescan`.

use mstar_codescan::{Role, StartUp, find_interrupts, scan};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};

/// The candidates for the interrupt handler, the best first, and notes.
///
/// `app` and `base` are the application and its run-time address, `closed` its `(start, end)` spans that are not read,
/// `start_up` the start-up code in front of it (closed parts blanked) and `start_up_base` the address of its first byte.
/// Returns `(rows, notes)`; a row is a dict with `address`, `role` (`entry` or `timer function`), `likely`,
/// `tick_word` (or None) and `evidence` (a list of sentences).
#[pyfunction]
#[pyo3(signature = (app, base, closed, start_up, start_up_base), text_signature = "(app, base, closed, start_up, start_up_base)")]
fn code_interrupts<'py>(
    py: Python<'py>,
    app: &Bound<'py, PyBytes>,
    base: u32,
    closed: Vec<(usize, usize)>,
    start_up: &Bound<'py, PyBytes>,
    start_up_base: u32,
) -> PyResult<(Vec<Bound<'py, PyDict>>, Vec<String>)> {
    let (bytes, code) = (app.as_bytes(), start_up.as_bytes());
    let found = py.detach(|| {
        let s = scan(bytes, base, &closed);
        let start_up = StartUp {
            code,
            base: start_up_base,
        };
        find_interrupts(bytes, base, &closed, &s, start_up)
    });
    let rows = found
        .candidates
        .into_iter()
        .map(|c| {
            let row = PyDict::new(py);
            row.set_item("address", c.address)?;
            let role = match c.role {
                Role::Entry => "entry",
                Role::TimerFunction => "timer function",
            };
            row.set_item("role", role)?;
            row.set_item("likely", c.likely)?;
            row.set_item("tick_word", c.tick_word)?;
            row.set_item("evidence", c.evidence)?;
            Ok(row)
        })
        .collect::<PyResult<Vec<_>>>()?;
    Ok((rows, found.notes))
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(code_interrupts, m)?)
}
