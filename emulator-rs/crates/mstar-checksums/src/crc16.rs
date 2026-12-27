//! Partition CRC-16: poly 0x8005, init 0, not reflected, xorout 0 (CRC-16/UMTS).

/// The partition CRC-16 polynomial.
pub const CRC16_PARTITION_POLY: u16 = 0x8005;

/// Slice width: bytes consumed per step (16 measured faster than 8).
const WIDTH: usize = 16;

/// `t[0]` is the classic byte table; `t[k][i]` is the CRC state after byte `i` followed by `k` zero bytes.
#[allow(clippy::indexing_slicing)] // const fn: `get_mut` is not const, and every index is below its loop bound
const fn tables() -> [[u16; 256]; WIDTH] {
    let mut t = [[0u16; 256]; WIDTH];
    let mut i = 0;
    while i < 256 {
        let mut c = (i as u16) << 8;
        let mut k = 0;
        while k < 8 {
            c = if c & 0x8000 != 0 { (c << 1) ^ CRC16_PARTITION_POLY } else { c << 1 };
            k += 1;
        }
        t[0][i] = c;
        i += 1;
    }
    let mut k = 1;
    while k < WIDTH {
        let mut i = 0;
        while i < 256 {
            let prev = t[k - 1][i];
            t[k][i] = (prev << 8) ^ t[0][(prev >> 8) as usize];
            i += 1;
        }
        k += 1;
    }
    t
}

static TABLES: [[u16; 256]; WIDTH] = tables();

/// One byte of lookup in table `k`; `x as u8` makes the index provably below 256 so there is no bounds check.
#[inline]
#[allow(clippy::indexing_slicing)]
fn lut(k: usize, x: u16) -> u16 {
    TABLES[k][usize::from(x as u8)]
}

/// Continue a partition CRC-16 from `crc` (0 to start) over `data`.
#[must_use]
pub fn crc16_partition_update(crc: u16, data: &[u8]) -> u16 {
    let mut crc = crc;
    let (chunks, rest) = data.as_chunks::<WIDTH>();
    for c in chunks {
        let w = crc ^ u16::from_be_bytes([c[0], c[1]]);
        crc = lut(15, w >> 8)
            ^ lut(14, w)
            ^ lut(13, u16::from(c[2]))
            ^ lut(12, u16::from(c[3]))
            ^ lut(11, u16::from(c[4]))
            ^ lut(10, u16::from(c[5]))
            ^ lut(9, u16::from(c[6]))
            ^ lut(8, u16::from(c[7]))
            ^ lut(7, u16::from(c[8]))
            ^ lut(6, u16::from(c[9]))
            ^ lut(5, u16::from(c[10]))
            ^ lut(4, u16::from(c[11]))
            ^ lut(3, u16::from(c[12]))
            ^ lut(2, u16::from(c[13]))
            ^ lut(1, u16::from(c[14]))
            ^ lut(0, u16::from(c[15]));
    }
    for &b in rest {
        crc = lut(0, (crc >> 8) ^ u16::from(b)) ^ (crc << 8);
    }
    crc
}

/// Partition CRC-16 of `data` (stored big endian at the end of a partition).
#[must_use]
pub fn crc16_partition(data: &[u8]) -> u16 {
    crc16_partition_update(0, data)
}

/// Streaming partition CRC-16.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Crc16Partition {
    state: u16,
}

impl Crc16Partition {
    /// A new state (CRC of the empty input, 0).
    #[must_use]
    pub const fn new() -> Self {
        Self { state: 0 }
    }

    /// Resume from a previous result.
    #[must_use]
    pub const fn from_state(state: u16) -> Self {
        Self { state }
    }

    /// Feed more bytes.
    pub fn update(&mut self, data: &[u8]) {
        self.state = crc16_partition_update(self.state, data);
    }

    /// The CRC of everything fed so far (the state is not consumed).
    #[must_use]
    pub const fn finalize(&self) -> u16 {
        self.state
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn check_value_and_empty() {
        assert_eq!(crc16_partition(&[]), 0);
        assert_eq!(crc16_partition(b"123456789"), 0xFEE8);
    }

    #[test]
    fn appending_the_crc_big_endian_gives_zero() {
        let crc = crc16_partition(b"123456789");
        assert_eq!(crc16_partition_update(crc, &crc.to_be_bytes()), 0);
    }

    #[test]
    fn streaming_matches_one_shot() {
        let mut c = Crc16Partition::new();
        c.update(b"1234");
        c.update(b"56789");
        assert_eq!(c.finalize(), 0xFEE8);
    }
}
