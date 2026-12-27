//! The core of the compiler's `flashfit.py`, byte for byte: the stock DEFLATE stream is kept except inside a few
//! windows, each replaced by exactly the same number of bits. The Python code is the reference; every tie rule here follows it. Nothing here reads files or computes a checksum or signature.
#![forbid(unsafe_code)]
// An index-heavy algorithm over tables of known size, as in `emu-deflate`.
#![allow(clippy::indexing_slicing, clippy::similar_names, clippy::many_single_char_names)]

mod bits;
mod block;
mod encode;
mod fit;
mod huffman;
mod lz;
mod optimal;
mod stream;
mod stretch;
mod tables;

pub use fit::{Fit, Fitter, Window};

/// Why there is no result.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Error {
    /// The Python `NoFit`: the same message, and the deficit in bits when the window was too small.
    NoFit {
        /// The text of the Python exception.
        message: String,
        /// Bits missing (0 when the failure is not about length).
        deficit: u64,
    },
    /// A broken invariant.
    Internal(String),
}

impl Error {
    pub(crate) fn no_fit(message: impl Into<String>) -> Self {
        Self::NoFit { message: message.into(), deficit: 0 }
    }
}

impl core::fmt::Display for Error {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        match self {
            Self::NoFit { message, .. } | Self::Internal(message) => f.write_str(message),
        }
    }
}

impl core::error::Error for Error {}
