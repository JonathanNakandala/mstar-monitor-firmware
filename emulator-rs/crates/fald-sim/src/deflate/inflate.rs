//! The inflater: `emu-deflate`'s, with this module's error.

use super::FormatError;

/// Inflate a raw deflate stream.
///
/// # Errors
/// On a malformed or cut-off stream.
pub fn inflate(data: &[u8]) -> Result<Vec<u8>, FormatError> {
    match emu_deflate::inflate_zlib(data, usize::MAX) {
        Ok((out, _)) => Ok(out),
        Err(_) => Err(FormatError("bad or cut-off deflate data")),
    }
}
