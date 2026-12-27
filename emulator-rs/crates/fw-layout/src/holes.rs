//! The ranges a dump loader leaves blank, and the two rules that keep a write from erasing them. The bytes are
//! only compared with 0xFF.

use crate::SECTOR;

/// PM code of both banks, then partition 0109.
pub const HOLES: [(i64, i64); 3] = [(0x1_25A0, 0x1_26D0), (0x2_25A0, 0x2_26D0), (0x15_E478, 0x17_E480)];

/// What a holed image holds as 0xFF: the loader rebuilds the last 7 bytes of each PM range.
pub const BLANKED: [(i64, i64); 3] = [(0x1_25A0, 0x1_26C9), (0x2_25A0, 0x2_26C9), (0x15_E478, 0x17_E480)];

fn blank(image: &[u8], start: i64, end: i64) -> bool {
    let range = usize::try_from(start).ok().zip(usize::try_from(end).ok());
    range.and_then(|(a, b)| image.get(a..b)).is_some_and(|part| part.iter().all(|&b| b == 0xFF))
}

/// The ranges of [`BLANKED`] that hold nothing but 0xFF in `image`.
#[must_use]
pub fn blank_ranges(image: &[u8]) -> Vec<(i64, i64)> {
    BLANKED.into_iter().filter(|&(a, b)| blank(image, a, b)).collect()
}

/// Why one of the named images may not stand for a chip, or `None`. The first holed one is named.
#[must_use]
pub fn image_refusal(images: &[(&str, &[u8])]) -> Option<String> {
    images.iter().find_map(|(name, image)| {
        let found = blank_ranges(image);
        let list: Vec<String> = found.iter().map(|(a, b)| format!("{a:#x}-{b:#x}")).collect();
        (!list.is_empty()).then(|| {
            format!(
                "the {name} image is holed: {} is blank, as a dump loader leaves it. Writing it would erase Secure \
R2 or PM code; use a whole read of the chip",
                list.join(", ")
            )
        })
    })
}

/// Why these 4 KB sectors may not be written, or `None`.
#[must_use]
pub fn sector_refusal(sectors: &[i64]) -> Option<String> {
    sectors.iter().find_map(|&sector| {
        HOLES.iter().find(|&&(start, end)| sector < end && sector.saturating_add(SECTOR) > start).map(|(a, b)| {
            format!(
                "sector {sector:#x} may not be written: it overlaps {a:#x}-{b:#x}, which dumps do not carry \
(Secure R2 / PM code); nothing here can preserve it"
            )
        })
    })
}
