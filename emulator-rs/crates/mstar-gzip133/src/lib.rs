//! The compressor the stock `MStar` firmware images were made with, byte for byte: an altered version of zlib.
//!
//! **This is altered source.** It is zlib 1.3.1's `deflate.c`, `deflate.h` and `trees.c` (Copyright (C) 1995-2024
//! Jean-loup Gailly and Mark Adler) rewritten in Rust, cut down to one job and changed where the stock streams differ
//! from zlib's. It is not the original software; zlib's licence is in the file `NOTICE` beside this crate's `Cargo.toml`.
//! The crate is named after the format it reproduces, the output of GNU gzip 1.3.3; it contains no code of gzip.
//!
//! # What was altered
//!
//! Left out: streaming, wrappers and checksums, flush modes, strategies, preset dictionaries, levels 0 to 3. The whole
//! input is given at once and the output is raw DEFLATE. The constant tables are computed at compile time by zlib's
//! `tr_static_init`. The bit buffer is 64 bits wide, and matches are compared eight bytes at a time.
//!
//! Changed to give the bytes seen in the stock streams (each point was observed by comparing outputs):
//!
//! * A block holds up to 32,767 symbols (zlib's `memLevel` 9), with zlib's usual 15-bit hash (`memLevel` 8).
//! * Every 4,096 symbols the block ends early when matches are rare and it already compresses to under half
//!   (`block_should_end` in `trees.rs`).
//! * Near the end of the input the search for matches is not limited to the bytes that are left: it goes on comparing
//!   with whatever the window holds after them, and that decides between equally good matches (`deflate.rs`).
#![forbid(unsafe_code)]
// zlib's algorithm works on index tables of fixed size; every index is bounded by the state it comes from.
#![allow(clippy::indexing_slicing)]

mod deflate;
mod huffman;
mod static_trees;
mod trees;

use std::fmt;

/// Why a compression failed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    /// The level is not 4 to 9.
    BadLevel(u32),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::BadLevel(level) => write!(f, "the level must be 4 to 9, not {level}"),
        }
    }
}

impl std::error::Error for Error {}

/// `data` as a raw DEFLATE stream, as the stock compressor writes it at `level` (4 to 9): no header, no trailer.
///
/// # Errors
/// [`Error::BadLevel`] for a level outside 4 to 9.
pub fn compress(data: &[u8], level: u32) -> Result<Vec<u8>, Error> {
    let config = deflate::configuration(level).ok_or(Error::BadLevel(level))?;
    Ok(deflate::DeflateState::new(data, config).deflate_slow())
}

/// The whole output file of the vendor's tool: the stream of [`compress`], the input size as u32 LE, then `BE EF`.
///
/// # Errors
/// As [`compress`].
pub fn compress_mscompress(data: &[u8], level: u32) -> Result<Vec<u8>, Error> {
    let mut out = compress(data, level)?;
    out.extend_from_slice(&(data.len() as u32).to_le_bytes());
    out.extend_from_slice(&[0xBE, 0xEF]);
    Ok(out)
}
