//! Least-significant-bit-first bit writer.

#[derive(Default)]
pub(crate) struct Bits {
    pub(crate) out: Vec<u8>,
    acc: u64,
    n: u32,
}

impl Bits {
    /// Append the low `count` bits of `value` (count at most 32).
    pub(crate) fn put(&mut self, value: u32, count: u32) {
        self.acc |= u64::from(value) << self.n;
        self.n += count;
        while self.n >= 8 {
            self.out.push(self.acc as u8);
            self.acc >>= 8;
            self.n -= 8;
        }
    }

    /// Zero-pad to a byte boundary and return the bytes.
    pub(crate) fn finish(mut self) -> Vec<u8> {
        if self.n > 0 {
            self.out.push(self.acc as u8);
        }
        self.out
    }
}
