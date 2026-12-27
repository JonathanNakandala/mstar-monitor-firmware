//! `mstar_native._core` AEON instruction decoding: the shared `emu-aeon-decode` crate for the Python tools.
//!
//! Every call covers a range or a whole image, never one instruction. Names and operands
//! follow the vendor's assembler.

use std::collections::HashMap;

use emu_aeon_decode::{Matched, Operand, length_class, match_form};
use emu_core::Addr;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList, PyString};

/// The printed numbers of a matched instruction: immediates, displacements and branch offsets, in operand order.
fn numbers(m: &Matched) -> Vec<i64> {
    let mut out = Vec::new();
    m.for_each_operand(Addr::new(0), |op| match *op {
        Operand::Imm(v) | Operand::Mem { off: v, .. } => out.push(i64::from(v)),
        Operand::Target(t) => out.push(i64::from(t.cast_signed())),
        Operand::Reg(_) | Operand::Vreg(_) | Operand::Tag(..) => {}
    });
    out
}

/// The decoder bound to the caller's form objects (one per vendor mnemonic), so that results refer to them directly.
#[pyclass(frozen, module = "mstar_native._core")]
struct AeonIsa {
    forms: HashMap<String, Py<PyAny>>,
}

#[pymethods]
impl AeonIsa {
    /// `forms` maps a vendor mnemonic to any object; a decoded mnemonic that is missing raises `ValueError`.
    #[new]
    fn new(forms: &Bound<'_, PyDict>) -> PyResult<Self> {
        let forms = forms
            .iter()
            .map(|(k, v)| Ok((k.cast::<PyString>()?.to_str()?.to_owned(), v.unbind())))
            .collect::<PyResult<_>>()?;
        Ok(Self { forms })
    }

    /// Linear walk of `data[at:at + size]`: a list of `(offset from at, form, length, word)`. An undecodable byte is
    /// `(offset, None, 1, byte)`. An instruction may extend past `at + size` but not past the end of `data`.
    #[pyo3(text_signature = "($self, data, at, size)")]
    fn run<'py>(
        &self,
        py: Python<'py>,
        data: &[u8],
        at: usize,
        size: usize,
    ) -> PyResult<Bound<'py, PyList>> {
        let out = PyList::empty(py);
        let end = at.saturating_add(size);
        let mut p = at;
        while p < end {
            let Some(rest) = data.get(p..).filter(|r| !r.is_empty()) else {
                return Err(PyValueError::new_err("range passes the end of the data"));
            };
            let rel = p - at;
            if let Some(m) = match_form(rest) {
                let form = self.form(py, m.name)?;
                out.append((rel, form, m.len, m.word))?;
                p += m.len;
            } else {
                out.append((rel, py.None(), 1usize, rest.first().copied().unwrap_or(0)))?;
                p += 1;
            }
        }
        Ok(out)
    }
}

impl AeonIsa {
    fn form(&self, py: Python<'_>, name: &str) -> PyResult<Py<PyAny>> {
        self.forms
            .get(name)
            .map(|f| f.clone_ref(py))
            .ok_or_else(|| PyValueError::new_err(format!("no form object for {name}")))
    }
}

/// Decode at EVERY byte offset and, where the instruction is one of `names` with a last operand that is a number,
/// give `offset + number` if it lands inside `data` and not on `offset`: the targets as native-endian `u32` `bytes`.
#[pyfunction]
#[pyo3(signature = (data, names), text_signature = "(data, names)")]
fn aeon_scan_targets<'py>(
    py: Python<'py>,
    data: &Bound<'py, PyBytes>,
    names: Vec<String>,
) -> Bound<'py, PyBytes> {
    let img = data.as_bytes();
    let targets = py.detach(|| {
        let mut out: Vec<u8> = Vec::new();
        for p in 0..img.len() {
            let Some(m) = img.get(p..).and_then(match_form) else {
                continue;
            };
            if !names.iter().any(|n| n == m.name) {
                continue;
            }
            let Some(&n) = numbers(&m).first() else {
                continue;
            };
            let t = p as i64 + n;
            if t >= 0 && t < img.len() as i64 && t != p as i64 {
                out.extend_from_slice(&(t as u32).to_ne_bytes());
            }
        }
        out
    });
    PyBytes::new(py, &targets)
}

/// Instruction boundaries from `start` up to `end` by the top three bits of each first byte, with `data[b] & mask` of
/// each: `(boundaries, skeleton)`. A final instruction that would pass `end` is left out.
#[pyfunction]
#[pyo3(signature = (data, start, end, mask), text_signature = "(data, start, end, mask)")]
fn aeon_skeleton<'py>(
    py: Python<'py>,
    data: &[u8],
    start: usize,
    end: usize,
    mask: u8,
) -> PyResult<(Bound<'py, PyList>, Bound<'py, PyBytes>)> {
    let (bounds, skel) = walk(data, start, end, mask)?;
    Ok((PyList::new(py, bounds)?, PyBytes::new(py, &skel)))
}

/// The walk of [`aeon_skeleton`], for callers that keep the result in Rust.
pub(crate) fn walk(
    data: &[u8],
    start: usize,
    end: usize,
    mask: u8,
) -> PyResult<(Vec<usize>, Vec<u8>)> {
    let room = end.min(data.len()).saturating_sub(start) / 3;
    let (mut bounds, mut skel) = (Vec::with_capacity(room), Vec::with_capacity(room));
    let mut i = start;
    while i < end {
        let Some(&first) = data.get(i) else {
            return Err(PyValueError::new_err("range passes the end of the data"));
        };
        let next = i + length_class(first);
        if next > end {
            break;
        }
        bounds.push(i);
        skel.push(first & mask);
        i = next;
    }
    Ok((bounds, skel))
}

/// `shingle.align`: the instruction boundary at or before `offset`, walking from the boundary `base`.
#[pyfunction]
#[pyo3(signature = (data, offset, base), text_signature = "(data, offset, base)")]
fn aeon_align(data: &[u8], offset: usize, base: usize) -> usize {
    let limit = offset.saturating_add(4).min(data.len());
    let (mut i, mut last) = (base, base);
    while offset > base && i < limit {
        let Some(&first) = data.get(i) else {
            break;
        };
        let next = i + length_class(first);
        if next > limit || i > offset {
            break;
        }
        last = i;
        i = next;
    }
    last
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<AeonIsa>()?;
    m.add_function(wrap_pyfunction!(aeon_scan_targets, m)?)?;
    m.add_function(wrap_pyfunction!(aeon_skeleton, m)?)?;
    m.add_function(wrap_pyfunction!(aeon_align, m)?)?;
    Ok(())
}
