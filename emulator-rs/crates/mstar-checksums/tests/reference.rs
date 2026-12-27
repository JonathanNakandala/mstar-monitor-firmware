//! The sliced implementations against bitwise references written here, independently of the crate tables:
//! every length 0..=300 and larger sizes, every start alignment 0..16, random splits for the streaming structs.
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use mstar_checksums::{
    Crc16Partition, Crc32Boot, Sum16, crc16_partition, crc16_partition_update, crc32_boot, crc32_boot_update, sum16,
};

fn crc32_bitwise(crc: u32, data: &[u8]) -> u32 {
    let mut crc = crc;
    for &b in data {
        crc ^= u32::from(b) << 24;
        for _ in 0..8 {
            crc = if crc & 0x8000_0000 != 0 { (crc << 1) ^ 0x04C1_1DB7 } else { crc << 1 };
        }
    }
    crc
}

fn crc16_bitwise(crc: u16, data: &[u8]) -> u16 {
    let mut crc = crc;
    for &b in data {
        crc ^= u16::from(b) << 8;
        for _ in 0..8 {
            crc = if crc & 0x8000 != 0 { (crc << 1) ^ 0x8005 } else { crc << 1 };
        }
    }
    crc
}

struct Lcg(u64);
impl Lcg {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
        self.0 >> 33
    }
    fn bytes(&mut self, n: usize) -> Vec<u8> {
        (0..n).map(|_| (self.next() & 0xFF) as u8).collect()
    }
    fn below(&mut self, n: usize) -> usize {
        (self.next() as usize) % n
    }
}

fn lengths() -> impl Iterator<Item = usize> {
    (0..=300).chain([511, 512, 513, 1000, 1023, 1024, 1025, 4095, 4096, 4097, 65_537, 100_003])
}

#[test]
fn every_length_and_alignment_matches_bitwise_reference() {
    let mut rng = Lcg(0x1234_5678);
    let big = rng.bytes(100_003 + 16);
    for len in lengths() {
        for align in 0..16 {
            let data = &big[align..align + len];
            assert_eq!(crc32_boot(data), crc32_bitwise(0, data), "crc32 len {len} align {align}");
            assert_eq!(crc16_partition(data), crc16_bitwise(0, data), "crc16 len {len} align {align}");
            let expected: u16 = data.iter().fold(0u16, |s, &b| s.wrapping_add(u16::from(b)));
            assert_eq!(sum16(data), expected, "sum16 len {len} align {align}");
        }
    }
}

#[test]
fn update_from_arbitrary_state_matches_reference() {
    let mut rng = Lcg(99);
    for len in 0..=300 {
        let data = rng.bytes(len);
        let (s32, s16) = (rng.next() as u32, rng.next() as u16);
        assert_eq!(crc32_boot_update(s32, &data), crc32_bitwise(s32, &data), "len {len}");
        assert_eq!(crc16_partition_update(s16, &data), crc16_bitwise(s16, &data), "len {len}");
    }
}

#[test]
fn degenerate_inputs() {
    for n in [0usize, 1, 7, 8, 9, 15, 16, 17, 255, 256, 257, 4096] {
        for fill in [0x00u8, 0xFF, 0x80, 0x01] {
            let data = vec![fill; n];
            assert_eq!(crc32_boot(&data), crc32_bitwise(0, &data), "fill {fill:#x} n {n}");
            assert_eq!(crc16_partition(&data), crc16_bitwise(0, &data), "fill {fill:#x} n {n}");
        }
    }
}

#[test]
fn random_splits_match_reference_for_streaming_structs() {
    let mut rng = Lcg(2026);
    for round in 0..300 {
        let len = rng.below(2000);
        let data = rng.bytes(len);
        let (mut a, mut b, mut c) = (Crc32Boot::new(), Crc16Partition::new(), Sum16::new());
        let mut at = 0;
        while at < len {
            // pieces of 0..=40 bytes: crosses every residue modulo 8 and 16, including empty pieces
            let take = rng.below(41).min(len - at);
            let piece = &data[at..at + take];
            a.update(piece);
            b.update(piece);
            c.update(piece);
            at += take;
        }
        assert_eq!(a.finalize(), crc32_bitwise(0, &data), "crc32 round {round} len {len}");
        assert_eq!(b.finalize(), crc16_bitwise(0, &data), "crc16 round {round} len {len}");
        assert_eq!(c.finalize(), sum16(&data), "sum16 round {round}");
    }
}

#[test]
fn single_byte_feeding_equals_one_shot() {
    let mut rng = Lcg(7);
    let data = rng.bytes(777);
    let (mut a, mut b) = (Crc32Boot::new(), Crc16Partition::new());
    for byte in data.chunks(1) {
        a.update(byte);
        b.update(byte);
    }
    assert_eq!(a.finalize(), crc32_boot(&data));
    assert_eq!(b.finalize(), crc16_partition(&data));
}

/// Timing, not a check: `cargo test --release -p mstar-checksums -- --ignored --nocapture timing`.
#[test]
#[ignore = "timing only"]
fn timing_4_mib() {
    let data = Lcg(1).bytes(4 * 1024 * 1024);
    let best = |f: &dyn Fn() -> u64| {
        (0..30)
            .map(|_| {
                let t = std::time::Instant::now();
                std::hint::black_box(f());
                t.elapsed().as_secs_f64() * 1000.0
            })
            .fold(f64::MAX, f64::min)
    };
    let c32 = best(&|| u64::from(crc32_boot(std::hint::black_box(&data))));
    let c16 = best(&|| u64::from(crc16_partition(std::hint::black_box(&data))));
    let s16 = best(&|| u64::from(sum16(std::hint::black_box(&data))));
    eprintln!("4 MiB best of 30: crc32_boot {c32:.3} ms, crc16_partition {c16:.3} ms, sum16 {s16:.3} ms");
}
