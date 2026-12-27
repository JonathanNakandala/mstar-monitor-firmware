//! A tiny little-endian byte codec for device snapshots (no dependencies, never panics).

use emu_core::{EmuError, EmuResult};

/// Appends fixed-width values and length-prefixed byte strings.
#[derive(Debug, Default)]
pub struct Writer(Vec<u8>);

impl Writer {
    /// An empty writer.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// One byte.
    pub fn u8(&mut self, v: u8) -> &mut Self {
        self.0.push(v);
        self
    }

    /// A bool as one byte.
    pub fn bool(&mut self, v: bool) -> &mut Self {
        self.u8(u8::from(v))
    }

    /// Four bytes.
    pub fn u32(&mut self, v: u32) -> &mut Self {
        self.0.extend_from_slice(&v.to_le_bytes());
        self
    }

    /// Eight bytes.
    pub fn u64(&mut self, v: u64) -> &mut Self {
        self.0.extend_from_slice(&v.to_le_bytes());
        self
    }

    /// A `u32` length, then the bytes.
    pub fn bytes(&mut self, v: &[u8]) -> &mut Self {
        self.u32(u32::try_from(v.len()).unwrap_or(u32::MAX));
        self.0.extend_from_slice(v);
        self
    }

    /// The finished buffer.
    #[must_use]
    pub fn finish(self) -> Vec<u8> {
        self.0
    }
}

/// Reads what [`Writer`] wrote; every read can fail with a truncation error.
#[derive(Debug)]
pub struct Reader<'a> {
    data: &'a [u8],
}

fn truncated() -> EmuError {
    EmuError::InvalidImage("snapshot is truncated".into())
}

impl<'a> Reader<'a> {
    /// Starts at the front of `data`.
    #[must_use]
    pub fn new(data: &'a [u8]) -> Self {
        Self { data }
    }

    fn take(&mut self, n: usize) -> EmuResult<&'a [u8]> {
        let (head, tail) = self.data.split_at_checked(n).ok_or_else(truncated)?;
        self.data = tail;
        Ok(head)
    }

    /// One byte.
    ///
    /// # Errors
    /// Truncated input.
    pub fn u8(&mut self) -> EmuResult<u8> {
        self.take(1)?.first().copied().ok_or_else(truncated)
    }

    /// A bool (any non-zero byte is true).
    ///
    /// # Errors
    /// Truncated input.
    pub fn bool(&mut self) -> EmuResult<bool> {
        Ok(self.u8()? != 0)
    }

    /// Four bytes.
    ///
    /// # Errors
    /// Truncated input.
    pub fn u32(&mut self) -> EmuResult<u32> {
        let b: [u8; 4] = self.take(4)?.try_into().map_err(|_| truncated())?;
        Ok(u32::from_le_bytes(b))
    }

    /// Eight bytes.
    ///
    /// # Errors
    /// Truncated input.
    pub fn u64(&mut self) -> EmuResult<u64> {
        let b: [u8; 8] = self.take(8)?.try_into().map_err(|_| truncated())?;
        Ok(u64::from_le_bytes(b))
    }

    /// A length-prefixed byte string.
    ///
    /// # Errors
    /// Truncated input.
    pub fn bytes(&mut self) -> EmuResult<&'a [u8]> {
        let n = self.u32()? as usize;
        self.take(n)
    }

    /// Succeeds only if everything was consumed.
    ///
    /// # Errors
    /// [`EmuError::InvalidImage`] on trailing bytes.
    pub fn done(&self) -> EmuResult<()> {
        if self.data.is_empty() { Ok(()) } else { Err(EmuError::InvalidImage("snapshot has trailing bytes".into())) }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trip_and_truncation() {
        let mut w = Writer::new();
        w.u8(7).bool(true).u32(0xdead_beef).u64(1 << 40).bytes(&[1, 2, 3]);
        let buf = w.finish();
        let mut r = Reader::new(&buf);
        assert_eq!((r.u8(), r.bool(), r.u32(), r.u64()), (Ok(7), Ok(true), Ok(0xdead_beef), Ok(1 << 40)));
        assert_eq!(r.bytes(), Ok(&[1u8, 2, 3][..]));
        assert_eq!(r.done(), Ok(()));
        for cut in 0..buf.len() {
            let mut r = Reader::new(&buf[..cut]);
            let all = (|| -> EmuResult<()> {
                r.u8()?;
                r.bool()?;
                r.u32()?;
                r.u64()?;
                r.bytes()?;
                r.done()
            })();
            assert!(all.is_err(), "cut at {cut}");
        }
    }
}
