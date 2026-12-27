//! Deterministic malformed-input generators (fault injection, offline). Two kinds: whole wire frames (to test the
//! validator and recorded-trace tools) and payloads (opcode and data, for the emulator, whose host always adds a correct
//! length and checksum).

use crate::frame::build_request;

/// xorshift64*: small, seedable, no dependency.
#[derive(Clone, Debug)]
pub struct Rng(u64);

impl Rng {
    /// A generator; seed 0 is replaced by a fixed non-zero value.
    #[must_use]
    pub fn new(seed: u64) -> Self {
        Self(if seed == 0 { 0x9E37_79B9_7F4A_7C15 } else { seed })
    }

    /// The next 64 bits.
    pub fn next_u64(&mut self) -> u64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    /// A value below `n` (`n` > 0).
    pub fn below(&mut self, n: usize) -> usize {
        (self.next_u64() >> 11) as usize % n.max(1)
    }

    /// A byte.
    pub fn byte(&mut self) -> u8 {
        (self.next_u64() >> 24) as u8
    }
}

/// One mutation of a wire frame: flip a byte, drop or add bytes, break the length flag.
pub fn mutate_frame(frame: &[u8], rng: &mut Rng) -> Vec<u8> {
    let mut f = frame.to_vec();
    match rng.below(5) {
        0 if !f.is_empty() => {
            let i = rng.below(f.len());
            if let Some(b) = f.get_mut(i) {
                *b ^= 1 << rng.below(8);
            }
        }
        1 if !f.is_empty() => {
            f.truncate(rng.below(f.len()));
        }
        2 => f.extend((0..=rng.below(4)).map(|_| rng.byte())),
        3 => {
            if let Some(b) = f.get_mut(2) {
                *b &= 0x7F;
            }
        }
        _ => f.clear(),
    }
    f
}

/// Payloads (opcode first) that probe parsers: every opcode with typical data, then length sweeps 0..=0x7F for the
/// opcodes whose handlers read a count, then `random` random ones. `seed` fixes the random part.
#[must_use]
pub fn payload_corpus(seed: u64, random: usize) -> Vec<Vec<u8>> {
    let mut out: Vec<Vec<u8>> = (0..=255u8).map(|op| vec![op, 0x10, 0, 0]).collect();
    out.extend((0..=255u8).map(|op| vec![op]));
    for op in [0x01u8, 0x03, 0x07, 0x0C, 0xE2, 0xE7, 0xF3, 0xC0, 0xC6, 0xC8, 0xCC] {
        for n in 0..=0x7Fusize {
            let mut p = vec![op];
            p.extend((1..n).map(|i| (i % 251) as u8));
            p.truncate(n.max(1));
            out.push(p);
        }
    }
    let mut rng = Rng::new(seed);
    for _ in 0..random {
        let n = 1 + rng.below(40);
        out.push((0..n).map(|_| rng.byte()).collect());
    }
    out.dedup();
    out
}

/// A corpus of mutated whole frames derived from valid requests.
#[must_use]
pub fn frame_corpus(seed: u64, count: usize) -> Vec<Vec<u8>> {
    let seeds = [
        build_request(&[1, 0x10]),
        build_request(&[3, 0x10, 0, 50]),
        build_request(&[0xF3, 0, 0]),
        build_request(&[0x0C]),
    ];
    let mut rng = Rng::new(seed);
    (0..count).map(|i| mutate_frame(seeds.get(i % seeds.len()).map_or(&[][..], Vec::as_slice), &mut rng)).collect()
}

#[cfg(test)]
mod tests;
