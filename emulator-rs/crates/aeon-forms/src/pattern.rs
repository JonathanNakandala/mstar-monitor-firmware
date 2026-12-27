//! One opcode row parsed into fixed bits and named fields (the characters are documented in `emu-aeon-decode`'s
//! `form.rs`: `0`/`1` fixed, `-` reserved zero, `.` ignored by the decoder, anything else names a field).

/// A parsed pattern.
#[derive(Clone, Debug)]
pub struct Pattern {
    /// Vendor form name.
    pub name: &'static str,
    /// Length in bytes.
    pub len: usize,
    /// The word with every field and ignored bit zero.
    pub base: u32,
    /// Bits the decoder ignores.
    pub ignored: u32,
    /// Bits that must be zero (`-`).
    pub reserved: u32,
    /// Named fields and their bit places, most significant first.
    pub fields: Vec<(char, Vec<u8>)>,
}

impl Pattern {
    /// Parses a row; `None` for a length that is not 16, 24 or 32 bits.
    #[must_use]
    pub fn parse(name: &'static str, pattern: &str) -> Option<Self> {
        let bits = pattern.chars().count();
        if !matches!(bits, 16 | 24 | 32) {
            return None;
        }
        let mut p = Self { name, len: bits / 8, base: 0, ignored: 0, reserved: 0, fields: Vec::new() };
        for (i, c) in pattern.chars().enumerate() {
            let place = u8::try_from(bits - 1 - i).ok()?;
            match c {
                '0' => {}
                '1' => p.base |= 1 << place,
                '-' => p.reserved |= 1 << place,
                '.' => p.ignored |= 1 << place,
                _ => match p.fields.iter_mut().find(|(k, _)| *k == c) {
                    Some((_, places)) => places.push(place),
                    None => p.fields.push((c, vec![place])),
                },
            }
        }
        Some(p)
    }

    /// `word` with `field` set to `value` (bits above the field width are dropped).
    #[must_use]
    pub fn put(&self, word: u32, field: usize, value: u32) -> u32 {
        let Some((_, places)) = self.fields.get(field) else { return word };
        let n = places.len();
        places.iter().enumerate().fold(word, |w, (i, place)| {
            let bit = (value >> (n - 1 - i)) & 1;
            (w & !(1 << place)) | (bit << place)
        })
    }

    /// Width in bits of a field.
    #[must_use]
    pub fn width(&self, field: usize) -> usize {
        self.fields.get(field).map_or(0, |(_, p)| p.len())
    }

    /// The word as big-endian bytes.
    #[must_use]
    pub fn bytes(&self, word: u32) -> Vec<u8> {
        word.to_be_bytes().iter().skip(4 - self.len).copied().collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn put_spreads_a_split_field() {
        let p = Pattern::parse("t", "1A0A00000000000B").unwrap_or_else(|| unreachable!());
        assert_eq!(p.fields.len(), 2);
        assert_eq!(p.put(p.base, 0, 0b11), 0xD000);
        assert_eq!(p.put(p.base, 0, 0b01), 0x9000);
        assert_eq!(p.put(0xFFFF, 1, 0), 0xFFFE);
        assert_eq!(p.bytes(0xD001), vec![0xD0, 0x01]);
    }

    #[test]
    fn odd_lengths_are_refused() {
        assert!(Pattern::parse("t", "10101010").is_none());
    }
}
