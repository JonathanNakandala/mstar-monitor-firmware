//! `mstar_native._core`: the shared MStar image crates for Python. This file holds the checksums and the module itself.
//!
//! The three checksum functions are pure and stateless, so the module declares itself free-thread safe
//! (`gil_used = false`). Input is `bytes` (zero copy) or any buffer of bytes (`bytearray`, `memoryview`, `mmap`,
//! `array('B')`); a non-bytes buffer is copied once under the attach state, so a concurrent writer cannot change it
//! mid-computation and no `unsafe` is needed. Each function also takes the running state (`init`), which is how
//! callers stream. The GIL is not released: the calls take about a millisecond per 4 MiB.

mod aeon;
mod bulk;
mod codescan;
mod fald;
mod flashfit;
mod gzip133;
mod image;
mod interrupts;
mod listing;
mod pmscan;
mod shingle;

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyInt};

/// Run `f` over the bytes of `obj`: `bytes` without a copy, other byte buffers through one copy.
fn with_bytes<T>(obj: &Bound<'_, PyAny>, f: impl FnOnce(&[u8]) -> T) -> PyResult<T> {
    if let Ok(bytes) = obj.cast::<PyBytes>() {
        return Ok(f(bytes.as_bytes()));
    }
    let type_name = || {
        obj.get_type()
            .name()
            .map_or_else(|_| "?".to_owned(), |n| n.to_string())
    };
    let buffer = pyo3::buffer::PyBuffer::<u8>::get(obj).map_err(|e| {
        if e.is_instance_of::<PyTypeError>(obj.py()) {
            PyTypeError::new_err(format!("expected a bytes-like object, got {}", type_name()))
        } else {
            PyTypeError::new_err(format!(
                "expected a buffer of bytes (format B), got {}",
                type_name()
            ))
        }
    })?;
    let copy = buffer.to_vec(obj.py())?;
    Ok(f(&copy))
}

/// The running state as an integer of `bits` width: `TypeError` for a non-int, `ValueError` outside `0..2**bits`.
fn state(init: &Bound<'_, PyAny>, bits: u32, name: &str) -> PyResult<u32> {
    if !init.is_instance_of::<PyInt>() {
        return Err(PyTypeError::new_err(format!(
            "{name} must be an int, got {}",
            init.get_type().name()?
        )));
    }
    let out_of_range =
        || PyValueError::new_err(format!("{name} must be in range 0..{}", 1u64 << bits));
    let value: i128 = init.extract().map_err(|_| out_of_range())?;
    u32::try_from(value)
        .ok()
        .filter(|v| u64::from(*v) < (1u64 << bits))
        .ok_or_else(out_of_range)
}

/// 16-bit sum of every byte (what Dell's updater compares), continuing from `init`.
#[pyfunction]
#[pyo3(signature = (data, init=None), text_signature = "(data, init=0)")]
fn sum16(data: &Bound<'_, PyAny>, init: Option<&Bound<'_, PyAny>>) -> PyResult<u16> {
    let start = init.map_or(Ok(0), |i| state(i, 16, "init"))?;
    with_bytes(data, |d| mstar_checksums::sum16_update(start as u16, d))
}

/// CRC-32 as the loader's DMA engine computes it (poly 0x04C11DB7, not reflected, no xorout), from state `init`.
#[pyfunction]
#[pyo3(signature = (data, init=None), text_signature = "(data, init=0)")]
fn crc32_boot(data: &Bound<'_, PyAny>, init: Option<&Bound<'_, PyAny>>) -> PyResult<u32> {
    let start = init.map_or(Ok(0), |i| state(i, 32, "init"))?;
    with_bytes(data, |d| mstar_checksums::crc32_boot_update(start, d))
}

/// Partition CRC-16 (poly 0x8005, not reflected, no xorout), from state `init`.
#[pyfunction]
#[pyo3(signature = (data, init=None), text_signature = "(data, init=0)")]
fn crc16_partition(data: &Bound<'_, PyAny>, init: Option<&Bound<'_, PyAny>>) -> PyResult<u16> {
    let start = init.map_or(Ok(0), |i| state(i, 16, "init"))?;
    with_bytes(data, |d| {
        mstar_checksums::crc16_partition_update(start as u16, d)
    })
}

/// Build information: (crate version, pyo3 version, abi flavour).
#[pyfunction]
fn build_info() -> (&'static str, &'static str, &'static str) {
    let abi = if cfg!(feature = "abi3t") {
        "abi3t"
    } else if cfg!(feature = "abi3") {
        "abi3"
    } else {
        "version-specific"
    };
    (env!("CARGO_PKG_VERSION"), "0.30.1", abi)
}

/// Deliberately panics, to prove panics surface as exceptions (test hook, not public API).
#[pyfunction]
#[allow(clippy::panic)]
fn _selftest_panic() {
    panic!("mstar_native selftest panic");
}

#[pymodule(gil_used = false)]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add_function(wrap_pyfunction!(sum16, m)?)?;
    m.add_function(wrap_pyfunction!(crc32_boot, m)?)?;
    m.add_function(wrap_pyfunction!(crc16_partition, m)?)?;
    m.add_function(wrap_pyfunction!(build_info, m)?)?;
    m.add_function(wrap_pyfunction!(_selftest_panic, m)?)?;
    aeon::register(m)?;
    listing::register(m)?;
    shingle::register(m)?;
    image::register(m)?;
    fald::register(m)?;
    gzip133::register(m)?;
    flashfit::register(m)?;
    pmscan::register(m)?;
    bulk::register(m)?;
    codescan::register(m)?;
    interrupts::register(m)?;
    Ok(())
}
