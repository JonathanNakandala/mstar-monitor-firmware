//! OSD resource partitions by structure. The partition table is read for every image (ids, sizes, flags: metadata only). A
//! partition is opened only when its id lies in the two families the Dell keeps its OSD data in, 0x0110 to 0x013f (fonts; the Dell uses 0110 to 0122, the Samsung images 0110 to 0133) and
//! 0x0800 to 0x08ff (bitmaps, strings); the Secure R2 id 0x0109, the other 0x01xx ids and everything else stay unopened. An
//! opened partition is inflated if the table flag says so and tested against the three container structures of the Dell: the
//! font tag, and the `MST\0` containers of bitmaps and strings (the parsers of `emu-osd` do the structure checks).

use crate::{Found, Grade, fingerprint};
use emu_osd::res::{BitmapBin, Font, StringBin};

/// The ids that may be opened, by id alone. The two key-rule ids are not: see [`may_open_row`].
#[must_use]
pub fn may_open(id: u16) -> bool {
    !KEY_IDS.contains(&id) && ((0x0110..=0x013f).contains(&id) || (0x0800..=0x08ff).contains(&id))
}

/// Whether a table row may be opened. For 0817 and 0827 (key partitions on some images) the id is not enough: they open only
/// when the row matches the released OSD resource fingerprint (length and compressed flag, then
/// [`fingerprint::verify`] on the inflated bytes). Any other row with those ids stays unopened.
#[must_use]
pub fn may_open_row(id: u16, length: u32, flags: u8) -> bool {
    if fingerprint::applies(id) { fingerprint::gate(id, length, flags) } else { may_open(id) }
}

/// Ids that hold key material on some images: table metadata only unless the released fingerprint matches.
pub const KEY_IDS: [u16; 2] = [0x0817, 0x0827];

/// What a partition's bytes are.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Kind {
    /// A bitmap container with this many images.
    Bitmaps(usize),
    /// A string container with this many languages.
    Strings(usize),
    /// A font with this cell size and bits per pixel (0 glyphs is a placeholder font).
    Font {
        /// Cell width.
        w: usize,
        /// Cell height.
        h: usize,
        /// Bits per pixel.
        bpp: usize,
    },
    /// A font with the `tNoF` tag that the Dell font parser refuses (another header variant); the text says why.
    FontVariant(String),
    /// None of the three.
    Other,
}

/// Tests decompressed bytes against the three structures.
#[must_use]
pub fn classify(d: &[u8]) -> Kind {
    if d.get(..4) == Some(b"MST\0") {
        if let Ok(b) = BitmapBin::parse(d) {
            return Kind::Bitmaps(b.len());
        }
        if let Ok(s) = StringBin::parse(d) {
            return Kind::Strings(s.languages());
        }
    }
    match Font::parse(d) {
        Ok(f) => Kind::Font { w: f.width, h: f.height, bpp: f.bpp },
        Err(e) if d.get(..4) == Some(b"tNoF") => Kind::FontVariant(e),
        Err(_) => Kind::Other,
    }
}

/// One table entry and what was found in it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Part {
    /// Partition id.
    pub id: u16,
    /// Flash offset.
    pub address: u32,
    /// Length.
    pub length: u32,
    /// Table flags (bit 2: compressed).
    pub flags: u8,
    /// The structure found, or why none.
    pub kind: Found<Kind>,
}

/// Lists the table and classifies the partitions that may be opened.
///
/// # Errors
/// The text of the partition-table error.
pub fn scan(image: &[u8]) -> Result<Vec<Part>, String> {
    let layout = mstar_image::locate(image).map_err(|e| format!("partition table: {e}"))?;
    Ok(layout
        .entries
        .iter()
        .map(|e| {
            let kind = if may_open_row(e.ident, e.length, e.flags) {
                open(image, e)
            } else {
                Found::unknown("not opened: the id is outside the Dell's OSD id families, or a key-rule id without the released fingerprint (table metadata only)")
            };
            Part { id: e.ident, address: e.address, length: e.length, flags: e.flags, kind }
        })
        .collect())
}

fn open(image: &[u8], e: &mstar_image::Entry) -> Found<Kind> {
    let at = e.address as usize;
    let Some(raw) = image.get(at..at + e.length as usize) else { return Found::unknown("lies outside the image") };
    let bytes = if e.flags & 4 == 0 { Ok(raw.to_vec()) } else { emu_osd::inflate(raw, 64 << 20) };
    match bytes {
        Err(m) => Found::unknown(format!("compressed stream does not inflate: {m}")),
        Ok(d) if fingerprint::applies(e.ident) && !fingerprint::verify(e.ident, &d) => {
            Found::unknown("released-resource structure check failed: not decoded")
        }
        Ok(d) => match classify(&d) {
            Kind::FontVariant(why) => Found {
                value: Some(Kind::FontVariant(why.clone())),
                grade: Grade::I,
                evidence: format!("tNoF tag, inflated {} bytes; the Dell parser says: {why}", d.len()),
            },
            Kind::Other => Found::unknown(format!(
                "opened; matches no container structure (inflated {} bytes, first four {:02x?})",
                d.len(),
                d.get(..4).unwrap_or(&[])
            )),
            k => Found::new(k, Grade::I, "container structure parses (same parsers as the Dell's)"),
        },
    }
}

/// The ids the renderer would need (fonts 0110 to 0122, bitmaps 0810, strings 0820) that were found with the right structure.
#[must_use]
pub fn renderer_ready(parts: &[Part]) -> bool {
    let has =
        |id: u16, f: &dyn Fn(&Kind) -> bool| parts.iter().any(|p| p.id == id && p.kind.value.as_ref().is_some_and(f));
    has(0x0810, &|k| matches!(k, Kind::Bitmaps(_)))
        && has(0x0820, &|k| matches!(k, Kind::Strings(_)))
        && [0x0110, 0x0111, 0x0112, 0x0120, 0x0121, 0x0122]
            .iter()
            .all(|&id| has(id, &|k| matches!(k, Kind::Font { .. })))
}

/// What the table and the opened partitions show, in one line: the bitmap and string containers and the font partitions.
#[must_use]
pub fn summary(parts: &[Part]) -> String {
    let ids = |f: &dyn Fn(&Kind) -> bool| -> String {
        let v: Vec<String> =
            parts.iter().filter(|p| p.kind.value.as_ref().is_some_and(f)).map(|p| format!("{:04x}", p.id)).collect();
        if v.is_empty() { "none".to_owned() } else { v.join(" ") }
    };
    format!(
        "bitmap containers: {}; string containers: {}; fonts the Dell parser reads: {}; tNoF fonts it refuses: {}",
        ids(&|k| matches!(k, Kind::Bitmaps(_))),
        ids(&|k| matches!(k, Kind::Strings(_))),
        ids(&|k| matches!(k, Kind::Font { .. })),
        ids(&|k| matches!(k, Kind::FontVariant(_))),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn strings() -> Vec<u8> {
        let mut d = vec![0u8; 0x84];
        d[..4].copy_from_slice(b"MST\0");
        d[4..8].copy_from_slice(&0x80u32.to_be_bytes());
        d[64..68].copy_from_slice(&1u32.to_be_bytes());
        d[68..72].copy_from_slice(&72u32.to_be_bytes());
        d[72..76].copy_from_slice(&1u32.to_be_bytes());
        d[80..84].copy_from_slice(&4u32.to_be_bytes());
        d
    }

    #[test]
    fn containers_are_told_apart_by_structure() {
        assert_eq!(classify(&strings()), Kind::Strings(1));
        let mut font = vec![0u8; 64];
        for (i, w) in [0x466F_4E74u32, 2, 0, 32, 32, 4, 0, 52, 52, 0, 0, 52, 0].iter().enumerate() {
            font[4 * i..4 * i + 4].copy_from_slice(&w.to_le_bytes());
        }
        assert_eq!(classify(&font), Kind::Font { w: 32, h: 32, bpp: 2 });
        assert_eq!(classify(&[1, 2, 3]), Kind::Other);
    }

    #[test]
    fn only_the_dell_id_families_may_be_opened() {
        assert!(may_open(0x0810) && may_open(0x0122) && may_open(0x0133) && may_open(0x0820));
        assert!(!may_open(0x0817) && !may_open(0x0827) && may_open(0x0816));
        // the key-rule ids open only on the released fingerprint
        assert!(may_open_row(0x0817, 5424, 4) && may_open_row(0x0827, 1648, 4) && may_open_row(0x0810, 99, 4));
        assert!(!may_open_row(0x0817, 5424, 0) && !may_open_row(0x0817, 289, 4) && !may_open_row(0x0827, 5424, 4));
        assert!(!may_open(0x0109) && !may_open(0x010f) && !may_open(0x0100) && !may_open(0x0001) && !may_open(0x0140));
    }

    /// An image holding `d` as one stored DEFLATE block (so the partition inflates), padded so the table length is `length`.
    fn image_with(d: &[u8], length: u32) -> (Vec<u8>, mstar_image::Entry) {
        let n = length as usize - 5;
        let mut body = d.to_vec();
        body.resize(n, 0);
        let len = u16::try_from(n).unwrap();
        let mut img = vec![1u8];
        img.extend(len.to_le_bytes());
        img.extend((!len).to_le_bytes());
        img.extend(body);
        (img, mstar_image::Entry { ident: 0, address: 0, length, flags: 4 })
    }

    #[test]
    fn a_key_rule_id_opens_only_as_the_released_resource() {
        use crate::fingerprint::fixtures::{bitmaps, strings};
        let found = |id: u16, d: &[u8], len: u32| {
            let (img, e) = image_with(d, len);
            open(&img, &mstar_image::Entry { ident: id, ..e })
        };
        // a released-family synthetic fixture decodes
        assert_eq!(found(0x0817, &bitmaps(20), 5424).value, Some(Kind::Bitmaps(20)));
        assert_eq!(found(0x0827, &strings(2, 102), 1648).value, Some(Kind::Strings(2)));
        // the same id and length with another structure, or a key-like payload, is not decoded and the message holds no bytes
        let keylike: Vec<u8> = (0..1648u32).map(|i| u8::try_from((i * 37 + 11) % 251).unwrap()).collect();
        for (id, d, len) in [(0x0817, bitmaps(19), 5424), (0x0827, strings(2, 101), 1648), (0x0827, keylike, 1648)] {
            let f = found(id, &d, len);
            assert!(f.value.is_none() && f.evidence.contains("structure check failed"), "{}", f.evidence);
        }
    }

    #[test]
    fn the_summary_lists_ids_by_structure() {
        let part = |id, kind| Part { id, address: 0, length: 0, flags: 4, kind: Found::new(kind, Grade::I, "t") };
        let s = summary(&[
            part(0x0816, Kind::Bitmaps(3)),
            part(0x0826, Kind::Strings(2)),
            part(0x0110, Kind::FontVariant("x".into())),
        ]);
        assert!(
            s.contains("bitmap containers: 0816")
                && s.contains("string containers: 0826")
                && s.contains("refuses: 0110"),
            "{s}"
        );
    }
}
