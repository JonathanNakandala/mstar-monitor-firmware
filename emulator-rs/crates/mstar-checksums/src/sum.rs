//! 16-bit byte sum.

/// Continue a byte sum from `sum` (0 to start) over `data`, modulo 65536.
#[must_use]
pub fn sum16_update(sum: u16, data: &[u8]) -> u16 {
    data.iter().fold(sum, |s, &b| s.wrapping_add(u16::from(b)))
}

/// Sum of all bytes of `data` modulo 65536 (what the Dell updater compares between file and chip read-back).
#[must_use]
pub fn sum16(data: &[u8]) -> u16 {
    sum16_update(0, data)
}

/// Streaming byte sum.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Sum16 {
    state: u16,
}

impl Sum16 {
    /// A new state (sum of the empty input, 0).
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
        self.state = sum16_update(self.state, data);
    }

    /// The sum of everything fed so far (the state is not consumed).
    #[must_use]
    pub const fn finalize(&self) -> u16 {
        self.state
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn check_value_empty_and_wrap() {
        assert_eq!(sum16(&[]), 0);
        assert_eq!(sum16(b"123456789"), 0x01DD);
        assert_eq!(sum16(&[0xFF; 257]), ((255u32 * 257) & 0xFFFF) as u16);
    }

    #[test]
    fn streaming_matches_one_shot() {
        let mut s = Sum16::new();
        s.update(b"12345");
        s.update(b"6789");
        assert_eq!(s.finalize(), 0x01DD);
    }
}
