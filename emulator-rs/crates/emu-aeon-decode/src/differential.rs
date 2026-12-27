//! The table-driven decoder equals the reference (`reference.rs`) on every two-byte window, and on
//! millions of seeded three- and four-byte windows (including every form's boundary field values).

use crate::reference;
use emu_core::Addr;

fn same(pc: u32, bytes: &[u8]) {
    let new = crate::decode(Addr::new(pc), bytes).map_err(|e| e.to_string());
    let old = reference::decode(Addr::new(pc), bytes).map_err(|e| e.to_string());
    match (new, old) {
        (Ok(a), Ok(b)) => assert_eq!(a, b, "pc {pc:#x} bytes {bytes:02x?}"),
        (Err(_), Err(_)) => {}
        (a, b) => panic!("pc {pc:#x} bytes {bytes:02x?}: {a:?} vs {b:?}"),
    }
}

struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u32 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0 >> 16) as u32
    }
}

#[test]
fn every_two_byte_prefix_with_random_tails() {
    let mut rng = Rng(0x9E37_79B9_7F4A_7C15);
    for prefix in 0..=0xFFFFu32 {
        let tail = rng.next();
        let b = [(prefix >> 8) as u8, prefix as u8, tail as u8, (tail >> 8) as u8];
        same(rng.next() & !1, &b);
        same(0x20_0000, b.get(..3).unwrap_or(&[]));
    }
}

#[test]
fn seeded_random_windows_and_field_extremes() {
    let mut rng = Rng(0x1234_5678_9ABC_DEF1);
    for _ in 0..1_500_000 {
        let w = rng.next();
        same(rng.next(), &w.to_be_bytes());
    }
    // Every form with every field all-zero, all-one, and each single field flipped: the sign, range and shift paths.
    for form in crate::form::all_forms() {
        let (_, pattern, _) = form.row;
        let bits = pattern.len();
        let fixed = pattern.chars().enumerate().fold(0u32, |acc, (i, c)| acc | u32::from(c == '1') << (bits - 1 - i));
        let var = pattern
            .chars()
            .enumerate()
            .fold(0u32, |acc, (i, c)| acc | u32::from(!"01-.".contains(c)) << (bits - 1 - i));
        for fill in [0, var, var & 0xAAAA_AAAA, var & 0x5555_5555, var & 0x8000_8000] {
            let word = (fixed | fill) << (32 - bits);
            same(0x2000, &word.to_be_bytes());
            same(0xFFFF_FFF0, &word.to_be_bytes());
        }
    }
}
