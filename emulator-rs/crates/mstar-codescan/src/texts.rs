//! ASCII texts in the application.

use crate::program::Program;

/// The fewest characters that count as a text.
pub const MIN_TEXT: usize = 5;

/// A run of printable characters that ends with a zero byte: `[start, end)` without the zero.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Text {
    /// Offset of the first character.
    pub start: usize,
    /// Offset of the zero byte.
    pub end: usize,
}

const fn printable(b: u8) -> bool {
    matches!(b, 0x20..=0x7e | b'\t' | b'\n' | b'\r')
}

/// Every text of at least [`MIN_TEXT`] characters with at least three letters or digits.
#[must_use]
pub fn texts(program: &Program) -> Vec<Text> {
    let mut out = Vec::new();
    let (mut start, mut word) = (0, 0);
    for at in 0..program.len() {
        match program.byte(at) {
            Some(b) if printable(b) => word += usize::from(b.is_ascii_alphanumeric()),
            end => {
                if end == Some(0) && at - start >= MIN_TEXT && word >= 3 {
                    out.push(Text { start, end: at });
                }
                (start, word) = (at + 1, 0);
            }
        }
    }
    out
}
