//! A whole EDID: finding it in a buffer, decoding base and extensions, hashing.

use crate::base::{self, Base, MAGIC};
use crate::bytes::{at, sha256_hex};
use crate::cta::Cta;
use crate::displayid::DisplayId;
use crate::mode::Mode;

/// A decoded EDID and the identity of its bytes.
#[derive(Clone, Debug)]
pub struct Edid {
    /// Offset in the scanned region.
    pub offset: usize,
    /// Bytes present (base block and extensions).
    pub length: usize,
    /// Bytes the extension count announces.
    pub expected_length: usize,
    /// SHA-256 of the bytes as found.
    pub sha256: String,
    /// SHA-256 with the serial number and serial text bytes zeroed, to compare units.
    pub sha256_no_serial: String,
    /// Every block sums to zero.
    pub checksums_ok: bool,
    /// Base block.
    pub base: Base,
    /// CTA-861 blocks.
    pub cta: Cta,
    /// `DisplayID` blocks.
    pub displayid: DisplayId,
    /// Extension tags in order.
    pub extension_tags: Vec<u8>,
}

fn sums(b: &[u8]) -> bool {
    b.len() == 128 && b.iter().fold(0u8, |a, c| a.wrapping_add(*c)) == 0
}

fn without_serial(b: &[u8]) -> Vec<u8> {
    let mut v = b.to_vec();
    let mut zero = |from: usize, len: usize| {
        if let Some(s) = v.get_mut(from..from + len) {
            s.fill(0);
        }
    };
    zero(12, 4);
    for i in [54, 72, 90, 108] {
        if at(b, i) == 0 && at(b, i + 1) == 0 && at(b, i + 3) == 0xFF {
            zero(i + 5, 13);
        }
    }
    zero(127, 1); // the checksum depends on the serial
    v
}

/// Decodes the EDID that starts at the beginning of `bytes`; `None` without the header.
#[must_use]
pub fn decode(bytes: &[u8], offset: usize) -> Option<Edid> {
    if bytes.len() < 128 || bytes.get(..8) != Some(&MAGIC[..]) {
        return None;
    }
    let base = base::decode(bytes);
    let expected_length = 128 * (1 + usize::from(base.extensions));
    let length = expected_length.min(bytes.len() / 128 * 128);
    let bytes = bytes.get(..length)?;
    let (mut cta, mut displayid, mut extension_tags) = (Cta::default(), DisplayId::default(), Vec::new());
    for block in bytes.as_chunks::<128>().0.iter().skip(1) {
        extension_tags.push(at(block, 0));
        match at(block, 0) {
            0x02 => cta.block(block),
            0x70 => displayid.block(block),
            _ => {}
        }
    }
    cta.finish();
    Some(Edid {
        offset,
        length,
        expected_length,
        sha256: sha256_hex(bytes),
        sha256_no_serial: sha256_hex(&without_serial(bytes)),
        checksums_ok: bytes.chunks(128).all(sums),
        base,
        cta,
        displayid,
        extension_tags,
    })
}

impl Edid {
    /// Every declaration, in block order.
    #[must_use]
    pub fn modes(&self) -> Vec<Mode> {
        [&self.base.modes, &self.cta.modes, &self.displayid.modes].into_iter().flatten().cloned().collect()
    }

    /// The kind of input the EDID itself names, and why.
    #[must_use]
    pub fn declared_interface(&self) -> (&'static str, &'static str) {
        match self.base.interface {
            Some(i) => (i, "input definition byte"),
            None if self.cta.hdmi => ("hdmi", "HDMI vendor block"),
            None => ("unknown", "nothing in the EDID names it"),
        }
    }

    /// Notes of what was not expanded.
    #[must_use]
    pub fn undecoded(&self) -> Vec<String> {
        let mut v: Vec<String> = [&self.base.undecoded, &self.cta.undecoded, &self.displayid.undecoded]
            .into_iter()
            .flatten()
            .cloned()
            .collect();
        v.extend(
            self.extension_tags.iter().filter(|t| !matches!(t, 0x02 | 0x70)).map(|t| format!("extension {t:#04x}")),
        );
        v.sort();
        v.dedup();
        v
    }
}

/// Every EDID in `data` whose base block checksum holds (a header match with a bad sum is a chance match).
#[must_use]
pub fn find_all(data: &[u8]) -> Vec<Edid> {
    data.windows(8)
        .enumerate()
        .filter(|(_, w)| *w == MAGIC)
        .filter(|(i, _)| data.get(*i..*i + 128).is_some_and(sums))
        .filter_map(|(i, _)| decode(data.get(i..)?, i))
        .collect()
}
