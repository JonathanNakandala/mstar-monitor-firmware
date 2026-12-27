//! Golden vectors: `mstar-py/vectors/gzip133.tsv`, the same file pytest reads, produced by the Python reference
//! (`mstarfw/codecs/_pygzip133.py`). Format and generator: `mstar-py/scripts/gen_gzip133_vectors.py`.
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use mstar_gzip133::{Error, compress, compress_mscompress};
use sha2::{Digest, Sha256};
use std::path::PathBuf;

struct Lcg(u32);

impl Lcg {
    fn next(&mut self) -> u32 {
        self.0 = self.0.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
        self.0 >> 24
    }
    fn below(&mut self, n: u32) -> u32 {
        self.next() % n
    }
}

fn decode_hex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

fn pattern(spec: &str) -> Vec<u8> {
    let parts: Vec<&str> = spec.split(':').collect();
    if parts[0] == "hex" {
        return decode_hex(parts[1]);
    }
    let num = |i: usize| -> u32 { parts[i].parse().unwrap() };
    match parts[1] {
        "zero" => vec![0; num(2) as usize],
        "ramp" => (0..num(2)).map(|i| (i & 0xFF) as u8).collect(),
        "lcg" => {
            let mut g = Lcg(num(2));
            (0..num(3)).map(|_| g.next() as u8).collect()
        }
        "words" => {
            let (mut g, n, alpha) = (Lcg(num(2)), num(3) as usize, num(4));
            let words: Vec<Vec<u8>> = (0..300)
                .map(|_| {
                    let len = 2 + g.below(38);
                    (0..len).map(|_| g.below(alpha) as u8).collect()
                })
                .collect();
            let mut out = Vec::new();
            while out.len() < n {
                if g.below(10) < 7 {
                    out.extend_from_slice(&words[g.below(300) as usize]);
                } else {
                    let k = 1 + g.below(8);
                    out.extend((0..k).map(|_| g.next() as u8));
                }
            }
            out.truncate(n);
            out
        }
        "noisy" => {
            let (mut g, n, period, one_in) = (Lcg(num(2)), num(3) as usize, num(4) as usize, num(5));
            let block: Vec<u8> = (0..period).map(|_| g.next() as u8).collect();
            (0..n).map(|i| if g.below(one_in) == 0 { g.next() as u8 } else { block[i % period] }).collect()
        }
        other => panic!("unknown pattern {other}"),
    }
}

#[test]
fn every_vector_matches_the_python_reference() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../mstar-py/vectors/gzip133.tsv");
    let text = std::fs::read_to_string(path).unwrap();
    let mut rows = 0;
    for line in text.lines().filter(|l| !l.starts_with('#') && !l.is_empty()) {
        let f: Vec<&str> = line.split('\t').collect();
        let out = compress(&pattern(f[1]), f[0].parse().unwrap()).unwrap();
        let digest = Sha256::digest(&out);
        let head = u64::from_be_bytes(digest[..8].try_into().unwrap());
        assert_eq!((out.len().to_string(), format!("{head:016x}")), (f[2].to_owned(), f[3].to_owned()), "{line}");
        rows += 1;
    }
    assert!(rows >= 60, "only {rows} vectors read");
}

#[test]
fn vendor_one_byte_golden() {
    // mscompress -c -u 0 -9 on the single byte a5: static block, size 1, BE EF (mstarfw/tests/test_gzip133.py)
    let out = compress_mscompress(&[0xA5], 9).unwrap();
    assert_eq!(out, decode_hex("5b0a0001000000beef"));
}

#[test]
fn empty_input_is_one_final_static_block() {
    assert_eq!(compress(&[], 9).unwrap(), [0x03, 0x00]);
}

#[test]
fn levels_outside_4_to_9_are_refused() {
    for level in [0, 1, 3, 10, 100] {
        assert_eq!(compress(b"abc", level), Err(Error::BadLevel(level)));
    }
}

#[test]
fn mscompress_trailer_is_the_size_and_be_ef() {
    let data = pattern("pat:words:1:5000:16");
    let out = compress_mscompress(&data, 9).unwrap();
    assert_eq!(&out[out.len() - 6..], [0x88, 0x13, 0, 0, 0xBE, 0xEF]);
    assert_eq!(&out[..out.len() - 6], &compress(&data, 9).unwrap()[..]);
}
