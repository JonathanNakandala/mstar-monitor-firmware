//! Errors, with the exact texts the Python reference raises.

use std::fmt;

/// Why an image could not be read. `Display` is the text of the Python `FormatError` / `BoundsError`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ImageError {
    /// No partition table magic in the image.
    TableNotFound,
    /// The table is closer to the start than the prefix distance.
    TableTooClose,
    /// No descriptor pattern before the prefix.
    DescriptorNotFound,
    /// The descriptor's end field is outside the image.
    EndOutOfRange,
    /// The table has no entries.
    EmptyTable,
    /// A read of `size` bytes at `at` leaves the `len`-byte buffer.
    Bounds {
        /// Bytes asked for.
        size: usize,
        /// Offset asked for.
        at: usize,
        /// Length of the buffer.
        len: usize,
    },
}

impl ImageError {
    /// `true` for the Python `BoundsError` subclass, `false` for a plain `FormatError`.
    #[must_use]
    pub fn is_bounds(&self) -> bool {
        matches!(self, Self::Bounds { .. })
    }
}

impl fmt::Display for ImageError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::TableNotFound => f.write_str("partition table magic 54 45 4c 09 58 33 69 00 not found"),
            Self::TableTooClose => f.write_str("partition table too close to the start"),
            Self::DescriptorNotFound => f.write_str("image descriptor not found"),
            Self::EndOutOfRange => f.write_str("descriptor end is out of range"),
            Self::EmptyTable => f.write_str("empty partition table"),
            Self::Bounds { size, at, len } => {
                write!(f, "read of {size} bytes at {at:#x} leaves the {len:#x}-byte buffer")
            }
        }
    }
}

impl std::error::Error for ImageError {}
