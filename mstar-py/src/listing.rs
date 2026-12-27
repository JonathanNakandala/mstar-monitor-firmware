//! `mstar_native._core.parse_listing` and `index_ngrams`: the shared `mstar-listing` crate for `mstarfw.image.transfer`.
//!
//! Both take and return packed buffers (`bytes` of native-endian `u32`), so the cost across the boundary is a handful
//! of objects, not one per instruction. The pure Python `Listing` is the reference (`mstarfw/image/_pylisting.py`).

use std::sync::Mutex;

use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

/// The table of masked instruction forms. One table is shared by the listings that are compared, so equal ids mean
/// equal forms across listings. Ids are dense and in order of first appearance.
#[pyclass(frozen, module = "mstar_native._core")]
struct FormTable {
    inner: Mutex<mstar_listing::Interner>,
}

#[pymethods]
impl FormTable {
    #[new]
    fn new() -> Self {
        Self {
            inner: Mutex::new(mstar_listing::Interner::default()),
        }
    }

    fn __len__(&self) -> PyResult<usize> {
        Ok(self
            .inner
            .lock()
            .map_err(|_| PyRuntimeError::new_err("form table poisoned"))?
            .count())
    }
}

fn pack<'py>(py: Python<'py>, values: impl IntoIterator<Item = u32>) -> Bound<'py, PyBytes> {
    let bytes: Vec<u8> = values.into_iter().flat_map(u32::to_ne_bytes).collect();
    PyBytes::new(py, &bytes)
}

type Parsed<'py> = (
    Bound<'py, PyBytes>,
    Bound<'py, PyBytes>,
    Bound<'py, PyBytes>,
    Vec<String>,
    Bound<'py, PyBytes>,
    Bound<'py, PyBytes>,
    usize,
);

/// Parse listing text (`bytes`), interning forms into `table`, into `(addr, ids, mnemonic_ids, mnemonics, ops_start, ops_end, n_forms)`.
///
/// The first three and the last two are `bytes` of native-endian `u32` per instruction (nops and unreadable lines
/// dropped); `ids` are equal exactly where the Python masked-instruction hash is equal. `ops_start`/`ops_end` are byte
/// offsets of each instruction's operand text in `data`. Raises `ValueError` for input whose Python result the
/// crate does not reproduce (non-ASCII bytes, an address that is negative or above 32 bits): the caller falls back.
#[pyfunction]
#[pyo3(signature = (data, table), text_signature = "(data, table)")]
fn parse_listing<'py>(
    py: Python<'py>,
    data: &Bound<'py, PyBytes>,
    table: &Bound<'py, FormTable>,
) -> PyResult<Parsed<'py>> {
    let bytes = data.as_bytes();
    let table = table.get();
    let parsed = py
        .detach(|| {
            let mut interner = table
                .inner
                .lock()
                .map_err(|_| "form table poisoned".to_owned())?;
            mstar_listing::parse_with(bytes, &mut interner).map_err(|e| e.to_string())
        })
        .map_err(PyValueError::new_err)?;
    Ok((
        pack(py, parsed.addr.iter().copied()),
        pack(py, parsed.ids.iter().copied()),
        pack(py, parsed.mn_ids.iter().copied()),
        parsed.mnemonics,
        pack(py, parsed.ops_span.iter().map(|s| s.0)),
        pack(py, parsed.ops_span.iter().map(|s| s.1)),
        parsed.n_forms,
    ))
}

/// The n-gram index of an id stream: `(grams, offsets, positions)` as `bytes` of native-endian `u32`, with the
/// semantics of `Listing.ngram_index(cap)`: bucket `b` is the gram `grams[b*n:(b+1)*n]` at `positions[offsets[b]:offsets[b+1]]`.
#[pyfunction]
#[pyo3(signature = (ids, n=4, cap=6), text_signature = "(ids, n=4, cap=6)")]
fn index_ngrams<'py>(
    py: Python<'py>,
    ids: &Bound<'py, PyBytes>,
    n: usize,
    cap: usize,
) -> PyResult<(
    Bound<'py, PyBytes>,
    Bound<'py, PyBytes>,
    Bound<'py, PyBytes>,
)> {
    let raw = ids.as_bytes();
    if raw.len() % 4 != 0 {
        return Err(PyValueError::new_err(
            "ids must be a whole number of u32 values",
        ));
    }
    let values: Vec<u32> = raw
        .as_chunks::<4>()
        .0
        .iter()
        .map(|c| u32::from_ne_bytes(*c))
        .collect();
    let index = py.detach(|| mstar_listing::ngram_index(&values, n, cap));
    Ok((
        pack(py, index.grams.iter().copied()),
        pack(py, index.offsets.iter().copied()),
        pack(py, index.positions.iter().copied()),
    ))
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<FormTable>()?;
    m.add_function(wrap_pyfunction!(parse_listing, m)?)?;
    m.add_function(wrap_pyfunction!(index_ngrams, m)?)?;
    Ok(())
}
