//! Banked code memory: whole 64 KiB images, the common area repeated in each (as the Python `Core.banks`).

/// Every image is padded with `0xFF` to this length so a fetch at `0xFFFF` can read its two operand bytes.
const IMAGE_LEN: usize = 0x1_0003;

/// The code images and the selected one.
#[derive(Clone, Debug)]
pub struct CodeBanks {
    banks: Vec<Vec<u8>>,
    active: usize,
}

impl CodeBanks {
    /// Builds the banks from raw images. No image at all gives one erased (all `0xFF`) bank.
    #[must_use]
    pub fn new(images: Vec<Vec<u8>>) -> Self {
        let mut banks: Vec<Vec<u8>> = images
            .into_iter()
            .map(|mut b| {
                if b.len() < IMAGE_LEN {
                    b.resize(IMAGE_LEN, 0xFF);
                }
                b
            })
            .collect();
        if banks.is_empty() {
            banks.push(vec![0xFF; IMAGE_LEN]);
        }
        Self { banks, active: 0 }
    }

    /// Number of banks.
    #[must_use]
    pub fn len(&self) -> usize {
        self.banks.len()
    }

    /// Always false: there is at least one bank.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        false
    }

    /// The selected bank.
    #[must_use]
    pub fn active(&self) -> usize {
        self.active
    }

    /// Selects a bank; false (and no change) if there is no such bank.
    pub fn select(&mut self, bank: usize) -> bool {
        let ok = bank < self.banks.len();
        if ok {
            self.active = bank;
        }
        ok
    }

    /// The byte at `addr` of the selected bank (`0xFF` beyond the padded image).
    #[inline]
    #[must_use]
    pub fn byte(&self, addr: usize) -> u8 {
        self.banks.get(self.active).and_then(|b| b.get(addr)).copied().unwrap_or(0xFF)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn padding_and_selection() {
        let mut c = CodeBanks::new(vec![vec![1, 2], vec![9]]);
        assert_eq!((c.byte(0), c.byte(1), c.byte(2), c.byte(0x10002)), (1, 2, 0xFF, 0xFF));
        assert!(c.select(1) && c.byte(0) == 9);
        assert!(!c.select(2) && c.active() == 1);
        assert_eq!(CodeBanks::new(vec![]).len(), 1);
    }
}
