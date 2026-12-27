//! Fuzz: `LatchRegion` against a byte map with snapshots (iter, clear, replay), range errors and overlap, from a
//! seeded generator (no dependency). `FUZZ_CASES` scales the run (default 64 sequences).
#![allow(clippy::unwrap_used, clippy::panic, clippy::cast_possible_truncation, clippy::indexing_slicing)]

use emu_bus::{LatchRegion, Region};
use emu_core::Width;
use std::collections::BTreeMap;

struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0
    }

    fn below(&mut self, n: u32) -> u32 {
        (self.next() >> 11) as u32 % n
    }
}

fn cases() -> u64 {
    std::env::var("FUZZ_CASES").ok().and_then(|v| v.parse().ok()).unwrap_or(64)
}

fn width(r: &mut Rng) -> Width {
    [Width::Byte, Width::Half, Width::Word][r.below(3) as usize]
}

fn model_read(model: &BTreeMap<u32, u8>, off: u32, w: Width) -> u32 {
    (0..w.bytes() as u32).fold(0, |a, i| a | u32::from(model.get(&(off + i)).copied().unwrap_or(0)) << (8 * i))
}

fn dump(l: &LatchRegion) -> BTreeMap<u32, u8> {
    l.iter().collect()
}

#[test]
fn fuzz_latch_sequences_with_snapshots_match_a_byte_map() {
    for case in 0..cases() {
        let mut r = Rng(0x9E37_79B9_7F4A_7C15 ^ (case + 1).wrapping_mul(0xD1B5_4A32_D192_ED03));
        let size = 1 + r.below(0x80);
        let mut latch = LatchRegion::new(size);
        let mut model: BTreeMap<u32, u8> = BTreeMap::new();
        let mut saved: Vec<BTreeMap<u32, u8>> = Vec::new();
        for _ in 0..r.below(300) {
            let (off, w) = (r.below(size + 6), width(&mut r));
            let fits = u64::from(off) + w.bytes() as u64 <= u64::from(size);
            match r.below(10) {
                0..=4 => {
                    let v = r.next() as u32;
                    assert_eq!(latch.write(off, w, v).is_ok(), fits, "case {case} write {off:#x}");
                    if fits {
                        for i in 0..w.bytes() as u32 {
                            model.insert(off + i, (v >> (8 * i)) as u8);
                        }
                    }
                }
                5..=7 => match latch.read(off, w) {
                    Ok(v) => assert!(fits && v == model_read(&model, off, w), "case {case} read {off:#x}"),
                    Err(_) => assert!(!fits, "case {case} read {off:#x} refused inside the region"),
                },
                8 => saved.push(dump(&latch)),
                _ => {
                    // Restore: clear, then replay a saved dump through the public write path.
                    let Some(snap) = saved.get(r.below(saved.len() as u32 + 1) as usize).cloned() else { continue };
                    latch.clear();
                    assert_eq!(dump(&latch).len(), 0);
                    for (a, b) in &snap {
                        latch.write(*a, Width::Byte, u32::from(*b)).unwrap();
                    }
                    model = snap;
                }
            }
            assert_eq!(dump(&latch), model, "case {case}: iter must list exactly the written bytes, in order");
        }
    }
}

#[test]
fn fuzz_latch_overlapping_widths_agree_with_byte_reads() {
    for case in 0..cases() {
        let mut r = Rng(0xA5A5_5A5A_1234_5678 ^ (case + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15));
        let mut latch = LatchRegion::new(0x40);
        for _ in 0..64 {
            let (off, w) = (r.below(0x3D), width(&mut r));
            if u64::from(off) + w.bytes() as u64 > 0x40 {
                continue;
            }
            let v = r.next() as u32;
            latch.write(off, w, v).unwrap();
            for i in 0..w.bytes() as u32 {
                assert_eq!(latch.read(off + i, Width::Byte).unwrap(), (v >> (8 * i)) & 0xFF);
            }
        }
    }
}
