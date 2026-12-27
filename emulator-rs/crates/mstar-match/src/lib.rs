//! Hot paths of the function matchers, shared with Python through `mstar_native`.
//!
//! The Python code is the reference; every function here gives the same results in the same order.
//!
//! * [`shingle`]: `mstarfw/image/shingle.py` and `transfer_names.py` (opcode-skeleton score, locate, function match).

// Lengths are those of instruction streams, far below 2^52; single letters are Python's own names (`a`, `b`, `d`, `s`).
#![allow(clippy::cast_precision_loss, clippy::many_single_char_names)]

pub mod shingle;
