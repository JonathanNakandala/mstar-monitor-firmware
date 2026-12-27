//! Python's slicing and `struct` rules, without panics.

use crate::Error;

/// The bounds Python gives `[start:end]` on a sequence of `len`: negative counts from the end, then clamped.
#[must_use]
pub fn bounds(len: usize, start: i64, end: i64) -> (usize, usize) {
    let fix = |v: i64| {
        let v = if v < 0 { v.saturating_add(len as i64).max(0) } else { v };
        usize::try_from(v).map_or(len, |v| v.min(len))
    };
    let a = fix(start);
    (a, fix(end).max(a))
}

/// `data[start:end]`.
#[must_use]
pub fn slice(data: &[u8], start: i64, end: i64) -> &[u8] {
    let (a, b) = bounds(data.len(), start, end);
    data.get(a..b).unwrap_or_default()
}

/// `data[start:end] = with` (the length may change).
pub fn assign(data: &mut Vec<u8>, start: i64, end: i64, with: &[u8]) {
    let (a, b) = bounds(data.len(), start, end);
    data.splice(a..b, with.iter().copied());
}

/// The `N` bytes `struct.unpack_from` reads at `at` (negative counts from the end).
///
/// # Errors
/// [`Error::Short`] when they are not all inside.
pub fn take<const N: usize>(data: &[u8], at: i64) -> Result<[u8; N], Error> {
    let at = if at < 0 {
        if at.saturating_add(N as i64) > 0 {
            return Err(Error::Short);
        }
        at.saturating_add(data.len() as i64)
    } else {
        at
    };
    let a = usize::try_from(at).map_err(|_| Error::Short)?;
    let end = a.checked_add(N).ok_or(Error::Short)?;
    data.get(a..end).and_then(|s| s.try_into().ok()).ok_or(Error::Short)
}

/// `struct.unpack_from("<I")`.
///
/// # Errors
/// [`Error::Short`].
pub fn le32(data: &[u8], at: i64) -> Result<u32, Error> {
    take(data, at).map(u32::from_le_bytes)
}

/// `int.from_bytes(data[start:end], "big")` for at most four bytes.
#[must_use]
pub fn be_int(data: &[u8], start: i64, end: i64) -> u32 {
    slice(data, start, end).iter().fold(0, |v, &b| v << 8 | u32::from(b))
}

/// `struct.pack_into("<{n}I")`.
///
/// # Errors
/// [`Error::Short`] when the words do not fit.
pub fn put_le32(data: &mut [u8], at: usize, words: &[u32]) -> Result<(), Error> {
    let end = words.len().checked_mul(4).and_then(|n| at.checked_add(n)).ok_or(Error::Short)?;
    let out = data.get_mut(at..end).ok_or(Error::Short)?;
    for (chunk, word) in out.as_chunks_mut::<4>().0.iter_mut().zip(words) {
        *chunk = word.to_le_bytes();
    }
    Ok(())
}
