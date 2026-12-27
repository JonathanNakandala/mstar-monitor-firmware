//! `mstar_native._core.gzip133_compress`: the shared `mstar-gzip133` crate for `mstarfw.codecs.gzip133`.
//!
//! `bytes` (zero copy) or any byte buffer in, `bytes` out. The pure Python `mstarfw/codecs/_pygzip133.py` is the
//! reference; `mstarfw/tests/test_gzip133_differential.py` compares the two. The GIL is released while compressing.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use super::with_bytes;

/// Raw DEFLATE of `data` as gzip 1.3.3 at `level` (4 to 9) writes it (no header, no trailer).
#[pyfunction]
#[pyo3(signature = (data, level=9), text_signature = "(data, level=9)")]
fn gzip133_compress<'py>(
    py: Python<'py>,
    data: &Bound<'py, PyAny>,
    level: u32,
) -> PyResult<Bound<'py, PyBytes>> {
    let out = with_bytes(data, |d| py.detach(|| mstar_gzip133::compress(d, level)))?
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(PyBytes::new(py, &out))
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(gzip133_compress, m)?)
}
