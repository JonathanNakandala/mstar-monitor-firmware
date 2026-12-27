//! A seeded random byte stream and its decode, one instruction per line, the way a disassembler walks it.

use crate::rows::decode_text;

/// xorshift64*; a fixed algorithm so a printed seed reproduces the stream.
pub struct Rng(u64);

impl Rng {
    /// A generator for `seed` (zero is mapped to a fixed nonzero state).
    #[must_use]
    pub const fn new(seed: u64) -> Self {
        Self(if seed == 0 { 0x9E37_79B9_7F4A_7C15 } else { seed })
    }

    /// The next 64 bits.
    pub fn next_u64(&mut self) -> u64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }
}

/// One decoded step.
#[derive(Clone, Debug)]
pub struct Step {
    /// Address.
    pub pc: u32,
    /// Bytes consumed.
    pub len: usize,
    /// Vendor text, `None` when undecodable (one byte consumed).
    pub text: Option<String>,
}

/// `count` random bytes and the instruction walk over them from `start`.
#[must_use]
pub fn walk(seed: u64, count: usize, start: u32) -> (Vec<u8>, Vec<Step>) {
    let mut rng = Rng::new(seed);
    let bytes: Vec<u8> = (0..count.div_ceil(8) * 8).flat_map(|_| rng.next_u64().to_le_bytes()).take(count).collect();
    let (mut at, mut steps) = (0usize, Vec::new());
    while at < bytes.len() {
        let rest = bytes.get(at..).unwrap_or_default();
        let pc = start.wrapping_add(at as u32);
        match decode_text(pc, rest) {
            Some((text, len, _)) => {
                steps.push(Step { pc, len, text: Some(text) });
                at += len;
            }
            None if decode_text_short(rest) => break,
            None => {
                steps.push(Step { pc, len: 1, text: None });
                at += 1;
            }
        }
    }
    (bytes, steps)
}

/// True when the tail is too short for the instruction its first byte announces (the walk stops there).
fn decode_text_short(rest: &[u8]) -> bool {
    use emu_aeon_decode::decode;
    use emu_core::Addr;
    decode(Addr::new(0), rest).is_err()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_stream_is_reproducible_and_covers_the_bytes() {
        let (a, sa) = walk(7, 4096, 0x1000);
        let (b, sb) = walk(7, 4096, 0x1000);
        assert_eq!(a, b);
        assert_eq!(sa.len(), sb.len());
        let used: usize = sa.iter().map(|s| s.len).sum();
        assert!(used <= a.len() && a.len() - used < 4);
        assert!(sa.iter().any(|s| s.text.is_none()) && sa.iter().any(|s| s.text.is_some()));
    }
}
