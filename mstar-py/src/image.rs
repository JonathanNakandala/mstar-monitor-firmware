//! `mstar_native._core` image layout functions: the shared `mstar-image` crate for `mstarfw.core.containers`.
//!
//! Bytes in, plain tuples out. A damaged image raises `ValueError` whose `args` are `(kind, message)`: `kind` is
//! `"bounds"` (the Python `BoundsError`) or `"format"` (`FormatError`), `message` the exact Python text. The Python
//! reference is `mstarfw/core/_pycontainers.py`; `tests/test_image_differential.py` compares the two.

use mstar_image::ImageError;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use super::with_bytes;

fn raise(e: &ImageError) -> PyErr {
    let kind = if e.is_bounds() { "bounds" } else { "format" };
    PyValueError::new_err((kind, e.to_string()))
}

type EntryTuple = (u16, u32, u32, u8);

fn tuples(entries: &[mstar_image::Entry]) -> Vec<EntryTuple> {
    entries
        .iter()
        .map(|e| (e.ident, e.address, e.length, e.flags))
        .collect()
}

/// Offset of the partition table magic.
#[pyfunction]
fn find_table(data: &Bound<'_, PyAny>) -> PyResult<usize> {
    with_bytes(data, |d| mstar_image::find_table(d).map_err(|e| raise(&e)))?
}

/// Offset of the descriptor (`prefix, load` for a known load address, 4-aligned, before `prefix`).
#[pyfunction]
fn find_descriptor(data: &Bound<'_, PyAny>, prefix: usize) -> PyResult<usize> {
    with_bytes(data, |d| {
        mstar_image::find_descriptor(d, prefix).map_err(|e| raise(&e))
    })?
}

/// `count` little-endian u32 words at `at`.
#[pyfunction]
#[pyo3(signature = (data, at, count=12))]
fn descriptor_words(data: &Bound<'_, PyAny>, at: usize, count: usize) -> PyResult<Vec<u32>> {
    with_bytes(data, |d| {
        mstar_image::descriptor_words(d, at, count).map_err(|e| raise(&e))
    })?
}

/// The table entries `(id, address, length, flags)`, strictly bounds checked, at least one.
#[pyfunction]
fn partition_entries(data: &Bound<'_, PyAny>, table_at: usize) -> PyResult<Vec<EntryTuple>> {
    with_bytes(data, |d| {
        mstar_image::parse_entries(d, table_at)
            .map(|e| tuples(&e))
            .map_err(|e| raise(&e))
    })?
}

/// `(table_at, prefix, descriptor_at, words[12], entries)` of an image, with the reference's checks and order.
#[pyfunction]
#[allow(clippy::type_complexity)]
fn locate_image(
    data: &Bound<'_, PyAny>,
) -> PyResult<(usize, usize, usize, Vec<u32>, Vec<EntryTuple>)> {
    with_bytes(data, |d| {
        mstar_image::locate(d)
            .map(|l| {
                (
                    l.table_at,
                    l.prefix,
                    l.descriptor_at,
                    l.desc.to_vec(),
                    tuples(&l.entries),
                )
            })
            .map_err(|e| raise(&e))
    })?
}

/// The second-slot word (+0x18) of the descriptor at `at`, or `None` outside the image.
#[pyfunction]
fn second_slot_word(data: &Bound<'_, PyAny>, at: usize) -> PyResult<Option<u32>> {
    with_bytes(data, |d| mstar_image::second_slot_word(d, at))
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(find_table, m)?)?;
    m.add_function(wrap_pyfunction!(find_descriptor, m)?)?;
    m.add_function(wrap_pyfunction!(descriptor_words, m)?)?;
    m.add_function(wrap_pyfunction!(partition_entries, m)?)?;
    m.add_function(wrap_pyfunction!(locate_image, m)?)?;
    m.add_function(wrap_pyfunction!(second_slot_word, m)?)?;
    Ok(())
}
