//! An LSB-first bit string that grows at the end, and bit access to byte strings.

#[derive(Clone, Default)]
pub(crate) struct Writer {
    words: Vec<u64>,
    pub(crate) n: usize,
}

impl Writer {
    /// Append the low `bits` (at most 57) of `value`; the value has no higher bits set.
    pub(crate) fn put(&mut self, value: u64, bits: u32) {
        let off = (self.n & 63) as u32;
        self.n += bits as usize;
        if bits == 0 {
            return;
        }
        if off == 0 {
            self.words.push(value);
            return;
        }
        if let Some(last) = self.words.last_mut() {
            *last |= value << off;
        }
        if off + bits > 64 {
            self.words.push(value >> (64 - off));
        }
    }

    pub(crate) fn append(&mut self, other: &Self) {
        let mut left = other.n;
        for &w in &other.words {
            let take = left.min(64);
            if take > 32 {
                self.put(w & 0xFFFF_FFFF, 32);
                self.put((w >> 32) & mask(take - 32), (take - 32) as u32);
            } else {
                self.put(w & mask(take), take as u32);
            }
            left -= take;
        }
    }

    /// Append `count` bits of `data` from bit `from` on.
    pub(crate) fn copy_from(&mut self, data: &[u8], from: usize, count: usize) {
        for k in (0..count).step_by(32) {
            let n = (count - k).min(32);
            self.put(peek(data, from + k) & mask(n), n as u32);
        }
    }

    /// Overwrite the bits of `data` from bit `at` on with this string.
    pub(crate) fn splice(&self, data: &mut [u8], at: usize) {
        for k in 0..self.n {
            let bit = (self.words[k >> 6] >> (k & 63)) & 1;
            let p = at + k;
            let byte = &mut data[p >> 3];
            *byte = (*byte & !(1 << (p & 7))) | ((bit as u8) << (p & 7));
        }
    }
}

fn mask(bits: usize) -> u64 {
    if bits >= 64 { u64::MAX } else { (1 << bits) - 1 }
}

/// At least 57 bits of `data` from bit `pos` on; zeros past the end.
pub(crate) fn peek(data: &[u8], pos: usize) -> u64 {
    let at = pos >> 3;
    let word = if let Some(Ok(chunk)) = data.get(at..at + 8).map(<[u8; 8]>::try_from) {
        u64::from_le_bytes(chunk)
    } else {
        let mut chunk = [0u8; 8];
        for (d, s) in chunk.iter_mut().zip(data.iter().skip(at)) {
            *d = *s;
        }
        u64::from_le_bytes(chunk)
    };
    word >> (pos & 7)
}
