//! `mstar_native._core` shingle matching: `mstar_match::shingle` for `mstarfw/image/{shingle,transfer_names}.py`.
//!
//! One call per image pair or per relocation; the skeleton walk is the one `aeon_skeleton` uses and its
//! boundaries never cross into Python. The GIL is released while matching.

use mstar_match::shingle::{self, Skeleton, names};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::aeon::walk;

/// `(function index, first target instruction, window, start, end, score, votes, runner-up (score, votes),
/// source prologue, target prologue)`.
type MatchTuple = (
    usize,
    usize,
    usize,
    usize,
    usize,
    f64,
    u32,
    Option<(f64, u32)>,
    bool,
    bool,
);

fn check_k(k: usize) -> PyResult<()> {
    if (1..=shingle::MAX_K).contains(&k) {
        Ok(())
    } else {
        Err(PyValueError::new_err("k must be 1..=4"))
    }
}

/// `match_shingles` over `funcs` = `(offset in src, size)`; `params` = `(k, MIN_INSTR, MAX_WINDOW, COMMON,
/// CANDIDATES)`.
#[pyfunction]
#[pyo3(text_signature = "(src, dst, funcs, mask, params)")]
fn shingle_match(
    py: Python<'_>,
    src: &[u8],
    dst: &[u8],
    funcs: Vec<(usize, usize)>,
    mask: u8,
    params: (usize, usize, usize, usize, usize),
) -> PyResult<Vec<MatchTuple>> {
    let (k, min_instr, max_window, common, candidates) = params;
    check_k(k)?;
    let p = names::Params {
        k,
        min_instr,
        max_window,
        common,
        candidates,
    };
    py.detach(|| {
        let (a_bounds, a_skel) = walk(src, 0, src.len(), mask)?;
        let (b_bounds, b_skel) = walk(dst, 0, dst.len(), mask)?;
        let a = Skeleton {
            bounds: &a_bounds,
            skel: &a_skel,
        };
        let b = Skeleton {
            bounds: &b_bounds,
            skel: &b_skel,
        };
        Ok(names::match_functions((src, a), (dst, b), &funcs, p)
            .into_iter()
            .map(|m| {
                (
                    m.func,
                    m.d,
                    m.w,
                    m.start,
                    m.end,
                    m.score,
                    m.votes,
                    m.rival,
                    m.src_prologue,
                    m.dst_prologue,
                )
            })
            .collect())
    })
}

/// `shingle.locate` over `data` walked from `base`: `(offset, score)`, best first.
#[pyfunction]
#[pyo3(text_signature = "(data, fp, base, mask, near, radius, k, top)")]
#[allow(clippy::too_many_arguments)]
fn shingle_locate(
    py: Python<'_>,
    data: &[u8],
    fp: &[u8],
    base: usize,
    mask: u8,
    near: Option<i64>,
    radius: Option<i64>,
    k: usize,
    top: usize,
) -> PyResult<Vec<(usize, f64)>> {
    check_k(k)?;
    py.detach(|| {
        let (bounds, skel) = walk(data, base, data.len(), mask)?;
        let target = Skeleton {
            bounds: &bounds,
            skel: &skel,
        };
        Ok(shingle::locate(target, fp, near, radius, k, top))
    })
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(shingle_match, m)?)?;
    m.add_function(wrap_pyfunction!(shingle_locate, m)?)?;
    Ok(())
}
