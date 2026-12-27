//! Boot CRC-32: poly 0x04C11DB7, init 0, not reflected, xorout 0.

/// The polynomial the BDMA CRC mode supports.
pub const CRC32_BOOT_POLY: u32 = 0x04C1_1DB7;

/// Slice width: bytes consumed per step. 16 measured faster than 8.
const WIDTH: usize = 16;

/// `t[0]` is the classic byte table; `t[k][i]` is the CRC state after byte `i` followed by `k` zero bytes, which is
/// what lets `WIDTH` bytes be folded with independent lookups.
#[allow(clippy::indexing_slicing)] // const fn: `get_mut` is not const, and every index is below its loop bound
const fn tables() -> [[u32; 256]; WIDTH] {
    let mut t = [[0u32; 256]; WIDTH];
    let mut i = 0;
    while i < 256 {
        let mut c = (i as u32) << 24;
        let mut k = 0;
        while k < 8 {
            c = if c & 0x8000_0000 != 0 { (c << 1) ^ CRC32_BOOT_POLY } else { c << 1 };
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
            t[k][i] = (prev << 8) ^ t[0][(prev >> 24) as usize];
            i += 1;
        }
        k += 1;
    }
    t
}

static TABLES: [[u32; 256]; WIDTH] = tables();

/// One byte of lookup in table `k`; `x as u8` makes the index provably below 256 so there is no bounds check.
#[inline]
#[allow(clippy::indexing_slicing)]
fn lut(k: usize, x: u32) -> u32 {
    TABLES[k][usize::from(x as u8)]
}

/// Continue a boot CRC-32 from `crc` (0 to start) over `data`.
#[must_use]
pub fn crc32_boot_update(crc: u32, data: &[u8]) -> u32 {
    let mut crc = crc;
    let (chunks, rest) = data.as_chunks::<WIDTH>();
    for c in chunks {
        let w = crc ^ u32::from_be_bytes([c[0], c[1], c[2], c[3]]);
        crc = lut(15, w >> 24)
            ^ lut(14, w >> 16)
            ^ lut(13, w >> 8)
            ^ lut(12, w)
            ^ lut(11, u32::from(c[4]))
            ^ lut(10, u32::from(c[5]))
            ^ lut(9, u32::from(c[6]))
            ^ lut(8, u32::from(c[7]))
            ^ lut(7, u32::from(c[8]))
            ^ lut(6, u32::from(c[9]))
            ^ lut(5, u32::from(c[10]))
            ^ lut(4, u32::from(c[11]))
            ^ lut(3, u32::from(c[12]))
            ^ lut(2, u32::from(c[13]))
            ^ lut(1, u32::from(c[14]))
            ^ lut(0, u32::from(c[15]));
    }
    for &b in rest {
        crc = lut(0, (crc >> 24) ^ u32::from(b)) ^ (crc << 8);
    }
    crc
}

/// Boot CRC-32 of `data` as the loader's DMA engine computes it.
#[must_use]
pub fn crc32_boot(data: &[u8]) -> u32 {
    crc32_boot_update(0, data)
}

/// Streaming boot CRC-32.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Crc32Boot {
    state: u32,
}

impl Crc32Boot {
    /// A new state (CRC of the empty input, 0).
    #[must_use]
    pub const fn new() -> Self {
        Self { state: 0 }
    }

    /// Resume from a previous result.
    #[must_use]
    pub const fn from_state(state: u32) -> Self {
        Self { state }
    }

    /// Feed more bytes.
    pub fn update(&mut self, data: &[u8]) {
        self.state = crc32_boot_update(self.state, data);
    }

    /// The CRC of everything fed so far (the state is not consumed).
    #[must_use]
    pub const fn finalize(&self) -> u32 {
        self.state
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn check_value_and_empty() {
        assert_eq!(crc32_boot(&[]), 0);
        assert_eq!(crc32_boot(b"123456789"), 0x89A1_897F);
    }

    #[test]
    fn streaming_matches_one_shot() {
        let mut c = Crc32Boot::new();
        c.update(b"1234");
        c.update(b"");
        c.update(b"56789");
        assert_eq!(c.finalize(), 0x89A1_897F);
        assert_eq!(Crc32Boot::from_state(crc32_boot(b"1234")).finalize(), crc32_boot(b"1234"));
    }
}
