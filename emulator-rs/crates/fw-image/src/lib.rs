//! The structures of a 16 MB flash image, the boot loader's checks, and the module and second-slot rules: the Rust
//! port of the reference emulator's `firmware`, `loader_emu.py`, `module.py` and `slots.py` of `fwtool/`. Nothing here opens a device. The Python tool remains the only writer.
//!
//! Inputs are hostile: Python's slicing and `struct` behaviour on short or odd images is kept (see [`bytes`]),
//! and nothing may panic.

#![forbid(unsafe_code)]

pub mod bytes;
mod error;
mod firmware;
pub mod loader;
pub mod module;
pub mod slots;

pub use error::Error;
pub use firmware::{Descriptor, INFLATE_LIMIT, Partition, Stream, app_stream, inflate, partition_stream, partitions};
