//! The loader-cost options (dynamic-programming split, block minimum, per-symbol weights) keep the stock stream's subset and
//! round-trip, and a block penalty cuts the block count.
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_deflate::{Options, compress, describe, inflate};

/// Mixed data: runs, a repeating phrase with changing numbers, and noise, about 400 KiB.
fn sample() -> Vec<u8> {
    let mut s: u64 = 12345;
    let mut out = Vec::new();
    while out.len() < 400_000 {
        s = s.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
        let r = (s >> 33) as u32;
        match r % 4 {
            0 => out.extend(std::iter::repeat_n((r >> 8) as u8, (r >> 16) as usize % 40 + 3)),
            1 => out.extend_from_slice(format!("item {} value {}\n", r % 977, r % 13).as_bytes()),
            2 => out.extend((0..(r >> 20) % 30).map(|k| (r >> k) as u8)),
            _ => out.extend_from_slice(b"the quick brown fox jumps over the lazy dog"),
        }
    }
    out
}

fn opts(pen: f64, dp: bool) -> Options {
    Options {
        iterations: 3,
        rounds: 2,
        chunk: 512,
        min_block_symbols: 4096,
        dp_split: dp,
        block_pen: pen,
        lit_pen: 2.0,
        match_pen: 6.0,
        max_dist: 32505,
        ..Options::default()
    }
}

#[test]
fn weighted_dp_stream_is_valid_and_in_the_stock_subset() {
    let data = sample();
    let s = compress(&data, &opts(5000.0, true));
    let (back, used) = inflate(&s).unwrap();
    assert!(back == data && used == s.len());
    let i = describe(&s).unwrap();
    assert_eq!(i.blocks, i.dynamic);
    assert!(i.max_code_len <= 15 && i.max_dist <= 32505 && i.max_block_symbols <= 32767);
    assert!(i.literals + i.matches > 0);
    assert!(i.blocks == 1 || i.min_block_symbols >= 4096, "{} blocks, smallest {}", i.blocks, i.min_block_symbols);
}

#[test]
fn block_penalty_cuts_blocks_and_min_block_is_kept() {
    let data = sample();
    let (free, dear) = (compress(&data, &opts(0.0, true)), compress(&data, &opts(20_000.0, true)));
    let (a, b) = (describe(&free).unwrap(), describe(&dear).unwrap());
    assert!(b.blocks <= a.blocks, "{} vs {}", b.blocks, a.blocks);
    for s in [&free, &dear] {
        assert_eq!(inflate(s).unwrap().0, data);
    }
    assert!(a.blocks == 1 || a.min_block_symbols >= 4096);
    assert!(b.blocks == 1 || b.min_block_symbols >= 4096);
}

#[test]
fn greedy_and_dp_both_round_trip_and_are_deterministic() {
    let data = sample();
    for dp in [false, true] {
        let (x, y) = (compress(&data, &opts(3000.0, dp)), compress(&data, &opts(3000.0, dp)));
        assert_eq!(x, y);
        assert_eq!(inflate(&x).unwrap().0, data);
    }
}

#[test]
fn reparse_that_grows_a_block_is_cut_back_under_the_maximum() {
    let data = sample();
    // a heavy match charge makes the reparse use more symbols than the split planned for; the cap must still hold
    let o = Options { max_block_symbols: 6000, match_pen: 40.0, ..opts(500.0, true) };
    let s = compress(&data, &o);
    assert_eq!(inflate(&s).unwrap().0, data);
    let i = describe(&s).unwrap();
    assert!(i.max_block_symbols <= 6000 && (i.blocks == 1 || i.min_block_symbols >= 4096), "{i:?}");
}
