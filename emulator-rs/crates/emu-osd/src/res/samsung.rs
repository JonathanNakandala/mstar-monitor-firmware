//! The Samsung G5's resources: 0816 (ARGB4444 and ARGB8888 pictures), 0826 (one string table per language) and four tNoF
//! fonts per language: 0x0110 + 0x10 * language + size slot (15 languages on 1005.3, 16 on 1012.1) [I]. A record's font
//! byte 3, 4, 5, 6 is the slot (16, 24, 24 and 32 pixel cells) [I: the sizes fit the rectangles].

use super::{BitmapBin, Containers, Font, Resources, StringBin, bitmaps, partition_in};

const SLOTS: u16 = 4;
const MAX_LANGUAGES: u16 = 16;

pub(super) fn from_flash(image: &[u8]) -> Result<Resources, String> {
    let c = Containers::SAMSUNG;
    let layout = mstar_image::locate(image).map_err(|e| format!("partition table: {e}"))?;
    let has = |id: u16| layout.entries.iter().any(|e| e.ident == id);
    let ids: Vec<u16> = (0..MAX_LANGUAGES)
        .map(|l| 0x0110 + 0x10 * l)
        .take_while(|&first| has(first))
        .flat_map(|first| (0..SLOTS).map(move |s| first + s))
        .collect();
    if ids.is_empty() {
        return Err("no font partition 0110: not a Samsung G5 image".into());
    }
    let mut allowed = ids.clone();
    allowed.extend([c.bitmaps, c.strings]);
    let fonts = ids
        .iter()
        .map(|&id| Font::parse(&partition_in(image, id, &allowed)?).map_err(|m| format!("font {id:04x}: {m}")))
        .collect::<Result<Vec<_>, _>>()?;
    Ok(Resources {
        bitmaps: BitmapBin::parse_all(&partition_in(image, c.bitmaps, &allowed)?, bitmaps::DELL_ALIGN)?,
        strings: StringBin::parse(&partition_in(image, c.strings, &allowed)?)?,
        fonts,
        group: usize::from(SLOTS),
    })
}

impl Resources {
    /// The font of slot `font_id - 3` in the group of language `lang` (group 0 if the image has no such language).
    pub(super) fn group_font(&self, font_id: u32, lang: usize) -> Option<&Font> {
        let slot = (font_id.saturating_sub(3) as usize).min(self.group.saturating_sub(1));
        let lang = if (lang + 1) * self.group <= self.fonts.len() { lang } else { 0 };
        self.fonts.get(lang * self.group + slot)
    }
}
