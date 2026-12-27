//! The stored table: 1056 bytes, four banks (one per SRAM), each `XOR`ed with one of its own entries.
#![allow(clippy::indexing_slicing)] // every index is bounded by the fixed grid and bank sizes

/// Previous-frame levels.
pub const ROWS: usize = 33;
/// Current-frame levels that are stored (code 255 is not).
pub const COLS: usize = 32;
/// Stored size in bytes.
pub const SIZE: usize = 1056;
/// Values per bank row.
const BANK_COLS: usize = 16;

/// One stored bank.
#[derive(Clone, Copy, Debug)]
pub struct Bank {
    /// Offset in the stored table.
    pub offset: usize,
    /// Stored bytes.
    pub len: usize,
    /// Position (in the bank) of the byte that is stored plain and is the XOR key of the others.
    pub key_at: usize,
    /// First previous index (0: even rows, 1: odd rows).
    pub prev0: usize,
    /// First current index (0: even columns, 1: odd columns).
    pub cur0: usize,
    /// Entries the stock loader writes into the SRAM; those past `len` are zero.
    pub sram_len: usize,
}

/// Banks A to D.
pub const BANKS: [Bank; 4] = [
    Bank { offset: 0, len: 272, key_at: 9, prev0: 0, cur0: 0, sram_len: 289 },
    Bank { offset: 272, len: 272, key_at: 19, prev0: 0, cur0: 1, sram_len: 272 },
    Bank { offset: 544, len: 256, key_at: 29, prev0: 1, cur0: 0, sram_len: 272 },
    Bank { offset: 800, len: 256, key_at: 39, prev0: 1, cur0: 1, sram_len: 256 },
];

/// Panel code of a level index (index 32 is code 255).
#[must_use]
pub fn code(index: usize) -> u8 {
    u8::try_from(index * 8).unwrap_or(255)
}

/// The decoded grid: `at(previous index, current index)` is the code to drive.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Table(pub [[u8; COLS]; ROWS]);

impl Table {
    /// Previous = current: the table that does nothing.
    #[must_use]
    pub fn identity() -> Self {
        Self([std::array::from_fn(code); ROWS])
    }

    /// Entry for a previous and a current level index.
    #[must_use]
    pub fn at(&self, prev: usize, cur: usize) -> u8 {
        self.0[prev][cur]
    }

    /// Decodes stored bytes (`None` if the length is not [`SIZE`]).
    #[must_use]
    pub fn decode(raw: &[u8]) -> Option<Self> {
        if raw.len() != SIZE {
            return None;
        }
        let mut grid = [[0; COLS]; ROWS];
        for b in BANKS {
            let bank = &raw[b.offset..b.offset + b.len];
            let key = bank[b.key_at];
            for (i, v) in bank.iter().enumerate() {
                grid[b.prev0 + 2 * (i / BANK_COLS)][b.cur0 + 2 * (i % BANK_COLS)] =
                    if i == b.key_at { *v } else { v ^ key };
            }
        }
        Some(Self(grid))
    }

    /// The plain (not `XOR`ed) values of one bank, in stored order.
    #[must_use]
    pub fn bank_values(&self, b: &Bank) -> Vec<u8> {
        (0..b.len).map(|i| self.0[b.prev0 + 2 * (i / BANK_COLS)][b.cur0 + 2 * (i % BANK_COLS)]).collect()
    }

    /// The bytes the stock loader expects.
    #[must_use]
    pub fn encode(&self) -> Vec<u8> {
        let mut out = Vec::with_capacity(SIZE);
        for b in BANKS {
            let values = self.bank_values(&b);
            let key = values[b.key_at];
            out.extend(values.iter().enumerate().map(|(i, v)| if i == b.key_at { *v } else { v ^ key }));
        }
        out
    }

    /// Cells where previous = current does not hold the code itself: every still picture would change.
    #[must_use]
    pub fn diagonal_errors(&self) -> usize {
        (0..COLS).filter(|i| self.0[*i][*i] != code(*i)).count()
    }

    /// Cells driven the wrong way (a rise below the target or a fall above it).
    #[must_use]
    pub fn direction_errors(&self) -> usize {
        self.cells().filter(|&(p, c, v)| (c > p && v < code(c)) || (c < p && v > code(c))).count()
    }

    /// Steps along the current code where the drive value falls.
    #[must_use]
    pub fn monotonic_errors(&self) -> usize {
        self.0.iter().map(|row| row.windows(2).filter(|w| w[1] < w[0]).count()).sum()
    }

    /// `(previous index, current index, value)` of every cell.
    pub fn cells(&self) -> impl Iterator<Item = (usize, usize, u8)> + '_ {
        self.0.iter().enumerate().flat_map(|(p, row)| row.iter().enumerate().map(move |(c, v)| (p, c, *v)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn encode_then_decode_is_the_same_grid() {
        let mut t = Table::identity();
        t.0[0][18] = 200; // the key entry of bank A
        t.0[20][3] = 1;
        let raw = t.encode();
        assert_eq!(raw.len(), SIZE);
        assert_eq!(raw[9], 200);
        assert_eq!(Table::decode(&raw), Some(t));
    }

    #[test]
    fn identity_passes_the_checks() {
        let t = Table::identity();
        assert_eq!((t.diagonal_errors(), t.direction_errors(), t.monotonic_errors()), (0, 0, 0));
    }
}
