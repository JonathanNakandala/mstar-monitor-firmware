//! The OSD resources of an image: bitmaps (0810), strings (0820) and the six font partitions (0110 to 0122), read from
//! the flash image in memory; on other boards the pair of containers of [`Containers`] and, on the Samsung, four fonts per
//! language (`samsung.rs`). Only ids on an allow-list are ever opened, and nothing is written.

mod allow;
mod bitmaps;
mod fonts;
mod samsung;
mod strings;
mod tight;

pub use allow::{Containers, allowed_containers, is_allowed};
pub use bitmaps::{BitmapBin, Rgba};
pub use fonts::Font;
pub use strings::StringBin;

use crate::inflate::inflate;

/// The partitions this crate reads: the fonts, the bitmaps and the strings (non-protected OSD data of the Dell).
pub const OSD_PARTITIONS: [u16; 8] = [0x0110, 0x0111, 0x0112, 0x0120, 0x0121, 0x0122, 0x0810, 0x0820];
const FONT_IDS: [u16; 6] = [0x0110, 0x0111, 0x0112, 0x0120, 0x0121, 0x0122];
const COMPRESSED: u8 = 0x04;
/// Cap on an inflated partition: the Samsung's pictures are 20,075,214 bytes.
const LIMIT: usize = 24 << 20;

/// Everything the renderer reads.
pub struct Resources {
    /// Bitmap container (0810).
    pub bitmaps: BitmapBin,
    /// String container (0820).
    pub strings: StringBin,
    /// The fonts in the order 0110, 0111, 0112, 0120, 0121, 0122; on the Samsung four per language (0110 to 0113, ...).
    pub fonts: Vec<Font>,
    /// Fonts per language group (0: the Dell's two sets of three).
    group: usize,
}

/// The bytes of one OSD partition of a flash image, decompressed if its table flag says so.
///
/// # Errors
/// An id outside [`OSD_PARTITIONS`] (refused), no table, no such partition, or a bad compressed stream.
pub fn partition(image: &[u8], id: u16) -> Result<Vec<u8>, String> {
    partition_in(image, id, &OSD_PARTITIONS)
}

/// As [`partition`] with an explicit allow-list (the fonts and the board's two containers, see [`Containers`]).
///
/// # Errors
/// An id outside `allowed` (refused), no table, no such partition, or a bad compressed stream.
pub fn partition_in(image: &[u8], id: u16, allowed: &[u16]) -> Result<Vec<u8>, String> {
    if !allowed.contains(&id) {
        return Err(format!("partition {id:04x} is not an OSD partition: refused"));
    }
    let layout = mstar_image::locate(image).map_err(|e| format!("partition table: {e}"))?;
    let e = layout.entries.iter().find(|e| e.ident == id).ok_or_else(|| format!("no partition {id:04x}"))?;
    let at = e.address as usize;
    let raw =
        image.get(at..at + e.length as usize).ok_or_else(|| format!("partition {id:04x} lies outside the image"))?;
    if e.flags & COMPRESSED == 0 {
        return Ok(raw.to_vec());
    }
    inflate(raw, LIMIT).map_err(|m| format!("partition {id:04x}: {m}"))
}

impl Resources {
    /// Reads the resources of a Dell UP2718Q image (0810 and 0820).
    ///
    /// # Errors
    /// A text naming the partition and what is wrong with it.
    pub fn from_flash(image: &[u8]) -> Result<Self, String> {
        Self::from_flash_for(image, Containers::DELL)
    }

    /// Reads the resources of an image whose containers are `c` (0811 and 0821 on the UP3218K): the fonts and exactly
    /// those two ids are opened. Only the two pairs of [`Containers`] are accepted whatever the caller says (the per-board
    /// check is [`is_allowed`], made by `OsdMap::parse`).
    ///
    /// # Errors
    /// A refusal for another pair, else a text naming the partition and what is wrong with it.
    pub fn from_flash_for(image: &[u8], c: Containers) -> Result<Self, String> {
        if c == Containers::SAMSUNG {
            return samsung::from_flash(image);
        }
        if c != Containers::DELL && c != Containers::UP3218K {
            return Err(format!(
                "partitions {:04x} and {:04x} are not OSD containers this crate opens: refused",
                c.bitmaps, c.strings
            ));
        }
        let mut allowed = FONT_IDS.to_vec();
        allowed.extend([c.bitmaps, c.strings]);
        let fonts: Vec<Vec<u8>> =
            FONT_IDS.iter().map(|&id| partition_in(image, id, &allowed)).collect::<Result<_, _>>()?;
        let fonts: Vec<&[u8]> = fonts.iter().map(Vec::as_slice).collect();
        Self::from_parts(&partition_in(image, c.bitmaps, &allowed)?, &partition_in(image, c.strings, &allowed)?, &fonts)
    }

    /// Builds the resources from decompressed partition bytes: 0810, 0820 and the fonts in the order 0110, 0111, 0112,
    /// 0120, 0121, 0122.
    ///
    /// # Errors
    /// A text naming the container and what is wrong with it.
    pub fn from_parts(bitmaps: &[u8], strings: &[u8], fonts: &[&[u8]]) -> Result<Self, String> {
        let fonts = fonts
            .iter()
            .zip(FONT_IDS)
            .map(|(d, id)| Font::parse(d).map_err(|m| format!("font {id:04x}: {m}")))
            .collect::<Result<Vec<_>, _>>()?;
        if fonts.len() != FONT_IDS.len() {
            return Err(format!("{} fonts given, {} needed", fonts.len(), FONT_IDS.len()));
        }
        Ok(Self {
            bitmaps: BitmapBin::parse_aligned(bitmaps, bitmaps::DELL_ALIGN)?,
            strings: StringBin::parse(strings)?,
            fonts,
            group: 0,
        })
    }

    /// The font a text record asks for (`font_id` 3, 4 or 5) under a language: the language setter picks set 1 (0120..0122)
    /// for language 6 and set 0 otherwise; an empty font falls back to 0112 (0122 for language 6).
    #[must_use]
    pub fn font(&self, font_id: u32, lang: usize) -> Option<&Font> {
        if self.group != 0 {
            return self.group_font(font_id, lang);
        }
        let set = usize::from(lang == 6) * 3;
        let slot = match font_id {
            3 => set,
            4 => set + 1,
            _ => set + 2,
        };
        let f = self.fonts.get(slot)?;
        if f.glyphs.is_empty() { self.fonts.get(set + 2) } else { Some(f) }
    }

    /// The fonts to look in, in order, for a character the record's own font does not have.
    pub(crate) fn fallbacks(&self, font_id: u32, lang: usize) -> Vec<&Font> {
        if self.group == 0 {
            return self.fonts.iter().filter(|f| !f.glyphs.is_empty()).collect();
        }
        // the same size only: this language, then every language in order
        std::iter::once(lang)
            .chain(0..self.fonts.len() / self.group)
            .filter_map(|l| self.group_font(font_id, l))
            .collect()
    }
}
