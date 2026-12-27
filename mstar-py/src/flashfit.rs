//! `mstar_native._core.FlashFit`: the shared `mstar-flashfit` crate for the compiler's `flashfit.py`.
//!
//! The pure Python code in that file is the reference and must give the same result. Inputs are
//! copied once into the object; the GIL is released while parsing and fitting.

use std::sync::{Mutex, PoisonError};

use mstar_flashfit::{Error, Fitter};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use super::with_bytes;

/// `(new stream, changed sectors, sectors that must change, tokens that must change, [(first, last, bits, spare)])`,
/// or the message of a `NoFit`.
type Answer<'py> = (
    Option<(
        Bound<'py, PyBytes>,
        Vec<i64>,
        Vec<i64>,
        usize,
        Vec<(i64, i64, usize, usize)>,
    )>,
    String,
);

fn error(e: Error) -> PyErr {
    match e {
        Error::NoFit { message, .. } => PyValueError::new_err(message),
        Error::Internal(message) => PyRuntimeError::new_err(message),
    }
}

/// A parsed stock stream with the application it must inflate to afterwards.
#[pyclass(frozen, module = "mstar_native._core")]
struct FlashFit {
    fitter: Fitter,
}

#[pymethods]
impl FlashFit {
    /// `ValueError` for a `NoFit` (a stored block, sizes that differ).
    #[new]
    fn new(
        py: Python<'_>,
        stream: &Bound<'_, PyAny>,
        old_app: &Bound<'_, PyAny>,
        new_app: &Bound<'_, PyAny>,
        base: i64,
        limit: i64,
    ) -> PyResult<Self> {
        let stream = with_bytes(stream, <[u8]>::to_vec)?;
        let old = with_bytes(old_app, <[u8]>::to_vec)?;
        let app = with_bytes(new_app, <[u8]>::to_vec)?;
        let fitter = py
            .detach(|| Fitter::new(stream, old, app, base, limit))
            .map_err(error)?;
        Ok(Self { fitter })
    }

    /// `say`, when given, gets every progress line as it happens.
    #[pyo3(signature = (max_grow, say=None))]
    fn fit<'py>(
        &self,
        py: Python<'py>,
        max_grow: i64,
        say: Option<Py<PyAny>>,
    ) -> PyResult<Answer<'py>> {
        let failed: Mutex<Option<PyErr>> = Mutex::new(None);
        let result = py.detach(|| {
            self.fitter.fit(max_grow, &mut |line| {
                let Some(say) = &say else { return };
                Python::attach(|py| {
                    if let Err(e) = say.call1(py, (line,)) {
                        failed
                            .lock()
                            .unwrap_or_else(PoisonError::into_inner)
                            .get_or_insert(e);
                    }
                });
            })
        });
        if let Some(e) = failed.into_inner().unwrap_or_else(PoisonError::into_inner) {
            return Err(e);
        }
        match result {
            Ok(fit) => {
                let windows = fit
                    .windows
                    .iter()
                    .map(|w| (w.sectors.0, w.sectors.1, w.bits, w.spare))
                    .collect();
                let stream = PyBytes::new(py, &fit.stream);
                Ok((
                    Some((stream, fit.changed, fit.must, fit.tokens, windows)),
                    String::new(),
                ))
            }
            Err(Error::NoFit { message, .. }) => Ok((None, message)),
            Err(e) => Err(error(e)),
        }
    }
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<FlashFit>()
}
