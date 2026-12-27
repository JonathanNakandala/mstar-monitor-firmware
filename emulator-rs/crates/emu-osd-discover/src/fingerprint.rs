//! The released OSD resource partitions 0817 (bitmaps) and 0827 (strings).
//!
//! These two ids were standing key-partition ids. decoded them on the KTC M27P20P, the GP27U, the Dough builds and (0827
//! only) the LG 28MQ780 as the `MStar` default OSD resource, and they are released by fingerprint plus structure, not by id.
//! The fingerprint is checked in two steps so that an unmatched partition is never opened: [`gate`] looks at table metadata only
//! (length and the compressed flag), [`verify`] at the inflated container. Read side only: no write path is opened, the
//! `mstarfw` protected-domain data still refuses every patch. Nothing here keeps or prints payload bytes.

/// The table length and entry counts of the released resources.
const BITMAP_LEN: u32 = 5424;
const STRING_LEN: u32 = 1648;
const BITMAPS: usize = 20;
const LANGUAGES: usize = 2;
const STRINGS: usize = 102;

fn be(d: &[u8], at: usize, n: usize) -> Option<usize> {
    d.get(at..at.checked_add(n)?).map(|b| b.iter().fold(0usize, |a, &x| (a << 8) | usize::from(x)))
}

/// True when `id` is one of the two released ids (the only ids the fingerprint applies to).
#[must_use]
pub fn applies(id: u16) -> bool {
    matches!(id, 0x0817 | 0x0827)
}

/// Table metadata gate: the row has the released length and the compressed flag (bit 2). Reads nothing.
#[must_use]
pub fn gate(id: u16, length: u32, flags: u8) -> bool {
    flags & 4 != 0
        && match id {
            0x0817 => length == BITMAP_LEN,
            0x0827 => length == STRING_LEN,
            _ => false,
        }
}

/// Structure check of the inflated bytes: `MST\0` magic, header size `0x42 + 5n` and 20 entries (0817); 2 languages of 102
/// strings with monotone, in-range offsets (0827).
#[must_use]
pub fn verify(id: u16, d: &[u8]) -> bool {
    if d.get(..4) != Some(b"MST\0") {
        return false;
    }
    match id {
        0x0817 => be(d, 0x40, 2) == Some(BITMAPS) && be(d, 4, 4) == Some(0x42 + 5 * BITMAPS),
        0x0827 => strings_ok(d).is_some(),
        _ => false,
    }
}

fn strings_ok(d: &[u8]) -> Option<()> {
    let hs = be(d, 4, 4)?;
    (be(d, 64, 4)? == LANGUAGES).then_some(())?;
    for l in 0..LANGUAGES {
        let t = be(d, 68 + 4 * l, 4)?;
        (be(d, t, 4)? == STRINGS).then_some(())?;
        let mut prev = 0;
        for i in 0..=STRINGS {
            let o = be(d, t + 4 + 4 * i, 4)?;
            (o >= prev && hs.checked_add(o)? <= d.len()).then_some(())?;
            prev = o;
        }
    }
    Some(())
}

/// Synthetic containers of the released shape, for the tests of this crate.
#[cfg(test)]
pub(crate) mod fixtures {
    pub(crate) fn bitmaps(n: usize) -> Vec<u8> {
        let mut d = vec![0u8; 0x42 + 5 * n];
        d[..4].copy_from_slice(b"MST\0");
        d[4..8].copy_from_slice(&u32::try_from(0x42 + 5 * n).unwrap().to_be_bytes());
        d[0x40..0x42].copy_from_slice(&u16::try_from(n).unwrap().to_be_bytes());
        for i in 0..n {
            d[0x42 + 4 * i..0x46 + 4 * i].copy_from_slice(&[0, 1, 0, 1]); // 1 x 1
            d[0x42 + 4 * n + i] = 1; // ARGB1555
        }
        d.resize(d.len() + 2 * n, 0);
        d
    }

    pub(crate) fn strings(languages: usize, count: usize) -> Vec<u8> {
        let hs = 0x80;
        let mut d = vec![0u8; hs + 8];
        d[..4].copy_from_slice(b"MST\0");
        d[4..8].copy_from_slice(&u32::try_from(hs).unwrap().to_be_bytes());
        d[64..68].copy_from_slice(&u32::try_from(languages).unwrap().to_be_bytes());
        for l in 0..languages {
            let t = d.len();
            d[68 + 4 * l..72 + 4 * l].copy_from_slice(&u32::try_from(t).unwrap().to_be_bytes());
            d.extend_from_slice(&u32::try_from(count).unwrap().to_be_bytes());
            d.extend((0..=count).flat_map(|i| u32::try_from(2 * i).unwrap().to_be_bytes()));
        }
        d
    }
}

#[cfg(test)]
mod tests {
    use super::fixtures::{bitmaps, strings};
    use super::*;

    #[test]
    fn the_gate_reads_table_metadata_only() {
        assert!(gate(0x0817, 5424, 4) && gate(0x0827, 1648, 4) && gate(0x0827, 1648, 0x14));
        assert!(!gate(0x0817, 5425, 4) && !gate(0x0827, 1648, 0) && !gate(0x0827, 5424, 4) && !gate(0x0816, 5424, 4));
        assert!(applies(0x0817) && applies(0x0827) && !applies(0x0816) && !applies(0x0109));
    }

    #[test]
    fn a_released_family_synthetic_fixture_verifies() {
        assert!(verify(0x0817, &bitmaps(20)) && verify(0x0827, &strings(2, 102)));
    }

    #[test]
    fn an_unmatched_structure_or_a_key_like_payload_does_not() {
        assert!(
            !verify(0x0817, &bitmaps(19)) && !verify(0x0827, &strings(2, 101)) && !verify(0x0827, &strings(3, 102))
        );
        let keylike: Vec<u8> = (0..1648u32).map(|i| u8::try_from((i * 37 + 11) % 251).unwrap()).collect();
        assert!(!verify(0x0817, &keylike) && !verify(0x0827, &keylike) && !verify(0x0816, &bitmaps(20)));
        let mut d = strings(2, 102);
        let last = d.len() - 2;
        d[last..].fill(0xFF); // an out-of-range final offset
        assert!(!verify(0x0827, &d));
    }
}
