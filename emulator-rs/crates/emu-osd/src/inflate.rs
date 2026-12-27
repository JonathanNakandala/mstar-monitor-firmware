//! The compressed partitions of an image: a raw DEFLATE stream (RFC 1951, no header), then the original size and `BE EF`.

/// Unpacks the raw DEFLATE stream at the start of `data`. What follows the final block is ignored.
///
/// # Errors
/// A text naming what is wrong with the stream, or that the output would pass `limit` bytes.
pub fn inflate(data: &[u8], limit: usize) -> Result<Vec<u8>, String> {
    emu_deflate::inflate_zlib(data, limit).map(|(out, _)| out).map_err(|e| format!("deflate: {e}"))
}

#[cfg(test)]
mod tests {
    use super::inflate;

    const STORED: [u8; 8] = [1, 3, 0, 0xfc, 0xff, b'a', b'b', b'c'];
    /// Fixed Huffman stream for "aaaaaa" from zlib.
    const FIXED: [u8; 5] = [0x4b, 0x4c, 0x04, 0x01, 0x00];

    #[test]
    fn a_stored_block_and_a_fixed_block() {
        assert_eq!(inflate(&STORED, 100).unwrap(), b"abc");
        assert_eq!(inflate(&FIXED, 100).unwrap(), b"aaaaaa");
    }

    #[test]
    fn what_follows_the_stream_is_ignored() {
        let with_trailer = [&FIXED[..], &[6, 0, 0, 0, 0xbe, 0xef]].concat();
        assert_eq!(inflate(&with_trailer, 100).unwrap(), b"aaaaaa");
    }

    #[test]
    fn a_stream_cut_anywhere_is_an_error() {
        for whole in [&STORED[..], &FIXED[..4]] {
            for cut in 0..whole.len() {
                assert!(inflate(&whole[..cut], 100).is_err(), "{cut}");
            }
        }
    }

    #[test]
    fn no_byte_over_the_limit() {
        for (whole, len) in [(&STORED[..], 3), (&FIXED[..], 6)] {
            assert!(inflate(whole, len).is_ok());
            let e = inflate(whole, len - 1).unwrap_err();
            assert!(e.contains("over the limit"), "{e}");
        }
    }
}
