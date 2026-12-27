//! Byte level helpers that reproduce the Python behaviour the listing parser relies on (ASCII input only).

/// Python's `str.strip()` whitespace for ASCII: space, `\t \n \r \x0b \x0c` and `\x1c`..`\x1f`.
pub(crate) const fn is_space(b: u8) -> bool {
    matches!(b, b' ' | b'\t' | b'\n' | b'\r' | 0x0b | 0x0c | 0x1c..=0x1f)
}

/// `data[s..e]`, or empty when the range is not inside `data` (never panics).
pub(crate) fn at(data: &[u8], s: usize, e: usize) -> &[u8] {
    data.get(s..e).unwrap_or(&[])
}

/// The span `(s, e)` inside `data` after `str.strip()`.
pub(crate) fn trim(data: &[u8], s: usize, e: usize) -> (usize, usize) {
    let slice = at(data, s, e);
    let lead = slice.iter().take_while(|b| is_space(**b)).count();
    if lead == slice.len() {
        return (e, e);
    }
    let trail = slice.iter().rev().take_while(|b| is_space(**b)).count();
    (s + lead, e - trail)
}

/// Lines as Python's universal newlines see them: `\n`, `\r\n` and `\r` end a line (the terminator is not part of it).
pub(crate) struct Lines<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> Lines<'a> {
    pub(crate) const fn new(data: &'a [u8]) -> Self {
        Self { data, pos: 0 }
    }
}

impl Iterator for Lines<'_> {
    type Item = (usize, usize);

    fn next(&mut self) -> Option<(usize, usize)> {
        let rest = self.data.get(self.pos..).filter(|r| !r.is_empty())?;
        let start = self.pos;
        match rest.iter().position(|b| matches!(b, b'\n' | b'\r')) {
            None => {
                self.pos = self.data.len();
                Some((start, self.pos))
            }
            Some(n) => {
                let end = start + n;
                let crlf = rest.get(n) == Some(&b'\r') && rest.get(n + 1) == Some(&b'\n');
                self.pos = end + if crlf { 2 } else { 1 };
                Some((start, end))
            }
        }
    }
}

/// Outcome of reading an address the way `int(text, 16)` does.
pub(crate) enum Addr {
    /// Python raises `ValueError`: the line is skipped.
    Invalid,
    /// Python accepts it but it is negative or does not fit `u32`: the caller must use the Python parser.
    OutOfRange,
    Value(u32),
}

/// `int(text, 16)` for ASCII `text`: optional surrounding whitespace, sign, `0x`/`0X` prefix, single underscores between digits.
pub(crate) fn parse_addr(text: &[u8]) -> Addr {
    let (s, e) = trim(text, 0, text.len());
    let mut rest = at(text, s, e);
    let negative = rest.first() == Some(&b'-');
    if matches!(rest.first(), Some(b'-' | b'+')) {
        rest = rest.get(1..).unwrap_or(&[]);
    }
    let mut after_prefix = false;
    if let [b'0', b'x' | b'X', tail @ ..] = rest {
        rest = tail;
        after_prefix = true;
    }
    // An underscore is valid only between two digits or right after the prefix; the number must end on a digit.
    let (mut value, mut digit_last, mut underscore_ok) = (0u64, false, after_prefix);
    for &b in rest {
        if b == b'_' {
            if !underscore_ok {
                return Addr::Invalid;
            }
            (digit_last, underscore_ok) = (false, false);
            continue;
        }
        let Some(d) = (b as char).to_digit(16) else { return Addr::Invalid };
        value = value.saturating_mul(16).saturating_add(u64::from(d));
        (digit_last, underscore_ok) = (true, true);
    }
    if !digit_last {
        return Addr::Invalid;
    }
    match u32::try_from(value) {
        Ok(v) if !(negative && v != 0) => Addr::Value(v),
        _ => Addr::OutOfRange,
    }
}
