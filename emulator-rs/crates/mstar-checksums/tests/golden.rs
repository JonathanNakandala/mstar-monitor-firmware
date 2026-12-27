//! Golden vectors: `mstar-py/vectors/checksums.tsv`, the same file pytest reads. Format and generator:
//! `mstar-py/scripts/gen_checksum_vectors.py`.
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use mstar_checksums::{crc16_partition, crc32_boot, sum16};
use std::path::PathBuf;

fn decode_hex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

fn pattern(spec: &str) -> Vec<u8> {
    let parts: Vec<&str> = spec.split(':').collect();
    match parts.as_slice() {
        ["zero", n] => vec![0; n.parse().unwrap()],
        ["ff", n] => vec![0xFF; n.parse().unwrap()],
        ["ramp", n] => (0..n.parse::<usize>().unwrap()).map(|i| (i & 0xFF) as u8).collect(),
        ["lcg", seed, n] => {
            let mut x: u32 = seed.parse().unwrap();
            (0..n.parse::<usize>().unwrap())
                .map(|_| {
                    x = x.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
                    (x >> 24) as u8
                })
                .collect()
        }
        _ => panic!("bad pattern {spec}"),
    }
}

#[test]
fn golden_vectors() {
    let text = std::fs::read_to_string(
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../mstar-py/vectors/checksums.tsv"),
    )
    .unwrap();
    let mut checked = 0;
    for line in text.lines().filter(|l| !l.starts_with('#') && !l.is_empty()) {
        let cols: Vec<&str> = line.split('\t').collect();
        let [func, input, expected] = cols.as_slice() else { panic!("bad line {line}") };
        let (kind, rest) = input.split_once(':').unwrap();
        let data = match kind {
            "hex" => decode_hex(rest),
            "pat" => pattern(rest),
            _ => panic!("bad input {input}"),
        };
        let got = match *func {
            "crc32_boot" => format!("{:08x}", crc32_boot(&data)),
            "crc16_partition" => format!("{:04x}", crc16_partition(&data)),
            "sum16" => format!("{:04x}", sum16(&data)),
            _ => panic!("bad function {func}"),
        };
        assert_eq!(&got, expected, "{func} {input}");
        checked += 1;
    }
    assert!(checked >= 200, "too few vectors: {checked}");
}
