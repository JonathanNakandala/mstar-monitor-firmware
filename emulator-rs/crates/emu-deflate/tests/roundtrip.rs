//! Round trips of the optimal encoder through the crate's strict inflater: random, structured and edge-case data, the output subset
//! (dynamic blocks only, code lengths at most 15, distances at most 32506, blocks at most 32767 symbols), determinism.
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_deflate::{Options, compress, inflate};

struct Lcg(u64);

impl Lcg {
    fn next(&mut self) -> u32 {
        self.0 = self.0.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
        (self.0 >> 33) as u32
    }
}

fn fast() -> Options {
    Options { iterations: 4, rounds: 2, ..Options::default() }
}

fn check(data: &[u8]) -> usize {
    let s = compress(data, &fast());
    let (back, used) = inflate(&s).unwrap();
    assert_eq!(back, data, "round trip");
    assert_eq!(used, s.len(), "no trailing bytes");
    s.len()
}

#[test]
fn edge_cases() {
    for data in [&b""[..], b"a", b"ab", b"aaa", b"abcabcabc", &[0u8; 1], &[0u8; 258], &[0u8; 259]] {
        check(data);
    }
    check(&vec![0u8; 100_000]);
    let all: Vec<u8> = (0..=255u8).collect();
    check(&all);
}

#[test]
fn random_data_stays_near_input_size() {
    let mut r = Lcg(1);
    let data: Vec<u8> = (0..70_000).map(|_| r.next() as u8).collect();
    let n = check(&data);
    assert!(n < data.len() + data.len() / 50, "random data expands by under 2 percent, got {n}");
}

#[test]
fn structured_data_compresses_and_is_deterministic() {
    let mut r = Lcg(7);
    let mut data = Vec::new();
    while data.len() < 300_000 {
        match r.next() % 4 {
            0 => data.extend(std::iter::repeat_n(r.next() as u8, (r.next() % 600) as usize)),
            1 => data.extend((0..r.next() % 200).map(|_| (r.next() % 16) as u8)),
            2 if data.len() > 40_000 => {
                let from = (r.next() as usize) % (data.len() - 300);
                let chunk: Vec<u8> = data[from..from + (r.next() % 300) as usize].to_vec();
                data.extend(chunk);
            }
            _ => data.extend(b"the quick brown fox jumps over the lazy dog".iter().take((r.next() % 44) as usize)),
        }
    }
    let a = compress(&data, &fast());
    assert_eq!(a, compress(&data, &fast()), "deterministic");
    assert_eq!(inflate(&a).unwrap().0, data);
    assert!(a.len() < data.len() / 2);
}

#[test]
fn subset_of_the_stock_format() {
    let mut r = Lcg(3);
    let mut data: Vec<u8> = (0..200_000).map(|_| (r.next() % 7) as u8 * 31).collect();
    data.extend_from_within(10..150_000);
    let s = compress(&data, &fast());
    let info = emu_deflate::describe(&s).unwrap();
    assert!(info.blocks >= 1 && info.dynamic == info.blocks, "dynamic blocks only");
    assert!(info.max_code_len <= 15 && info.max_dist <= 32506 && info.max_block_symbols <= 32767, "{info:?}");
    assert_eq!(inflate(&s).unwrap().0, data);
}

#[test]
fn shorter_distance_limit_is_respected() {
    let mut r = Lcg(5);
    let base: Vec<u8> = (0..3000).map(|_| r.next() as u8).collect();
    let data: Vec<u8> = base.iter().cycle().take(60_000).copied().collect();
    let o = Options { max_dist: 4096, ..fast() };
    let s = compress(&data, &o);
    assert!(emu_deflate::describe(&s).unwrap().max_dist <= 4096);
    assert_eq!(inflate(&s).unwrap().0, data);
}

#[test]
fn corrupt_streams_are_refused() {
    let data: Vec<u8> = (0..20_000u32).map(|i| (i % 251) as u8).collect();
    let s = compress(&data, &fast());
    assert!(inflate(&s[..s.len() - 3]).is_err());
    assert!(inflate(&[0x07]).is_err(), "block type 3");
}
