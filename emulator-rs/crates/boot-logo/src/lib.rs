//! The boot-logo animation of the Dell UP2718Q: partition `0880`, a `MST\0` bitmap container of 24 frames.
//!
//! The Python readers this ports are the reference emulator's `logo_0880` and the bitmap part of
//! `mstarfw/codecs/resources.py`. Extracted pictures are vendor art: write them only under `.mstarfw/`.

pub mod container;
pub mod manifest;
pub mod partition;
pub mod picture;
pub mod show;

/// The flash partition that holds the animation.
pub const PARTITION: u16 = 0x0880;

/// Why an operation failed.
#[derive(Debug, thiserror::Error)]
pub enum Error {
    /// Not a bitmap container this code reads.
    #[error("bitmap container: {0}")]
    Container(&'static str),
    /// The image or its partition is not as expected.
    #[error("image: {0}")]
    Image(String),
    /// The picture cannot be read or used.
    #[error("picture: {0}")]
    Picture(String),
    /// The compressed stream is larger than the room in the partition.
    #[error("the compressed stream needs {needed} bytes, the partition has room for {room}")]
    TooLarge {
        /// Bytes of the new stream.
        needed: usize,
        /// Bytes available.
        room: usize,
    },
    /// The emulator stopped.
    #[error("emulator: {0}")]
    Emulator(String),
}

/// The crate's result.
pub type Result<T> = std::result::Result<T, Error>;
