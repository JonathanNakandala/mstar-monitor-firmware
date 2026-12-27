//! Which bitmap and string partitions a board's OSD map may name. The renderer opens only the six font ids and the two
//! container ids of the map's board; the allow-list is per board and by id, so a map cannot make the crate open any other
//! partition. Read side only, nothing is written.
//!
//! * `dell-up2718q`: 0810 and 0820 (the Dell's own).
//! * `dell-up3218k` and `dell-up3218k-m2t102` (the two firmware copies, M2T204 and M2T102): 0811 and 0821.
//! * `samsung-odyssey-g5` (both builds): 0816 and 0826, with the fonts 0110 to 0203 (each font checked for structure when it is parsed).
//!
//! 0817 and 0827 (KTC, GP27U, Dough) are released only by a table-length and structure fingerprint, which
//! this crate does not check, so they are not in the list: a KTC map needs the fingerprint gate first (`emu-osd-discover`).

/// The two container partitions of one board.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Containers {
    /// Bitmap container id.
    pub bitmaps: u16,
    /// String container id.
    pub strings: u16,
}

impl Containers {
    /// The Dell UP2718Q's: 0810 and 0820 (also what a map without a `partitions` section means).
    pub const DELL: Self = Self { bitmaps: 0x0810, strings: 0x0820 };
    /// The UP3218K's: 0811 and 0821.
    pub const UP3218K: Self = Self { bitmaps: 0x0811, strings: 0x0821 };
    /// The Samsung G5's: 0816 and 0826.
    pub const SAMSUNG: Self = Self { bitmaps: 0x0816, strings: 0x0826 };
}

/// The container pairs a map of `board` may name.
#[must_use]
pub fn allowed_containers(board: &str) -> &'static [Containers] {
    match board {
        "dell-up2718q" | "dell-up2718q-update" => &[Containers::DELL],
        "dell-up3218k" | "dell-up3218k-m2t102" => &[Containers::UP3218K],
        "samsung-odyssey-g5" => &[Containers::SAMSUNG],
        _ => &[],
    }
}

/// True when a map of `board` may name `c`: the Dell pair is always fine (it is the default), another pair only if listed.
#[must_use]
pub fn is_allowed(board: &str, c: Containers) -> bool {
    c == Containers::DELL || allowed_containers(board).contains(&c)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_allow_list_is_per_board() {
        assert!(
            is_allowed("dell-up3218k", Containers::UP3218K)
                && is_allowed("dell-up3218k-m2t102", Containers::UP3218K)
                && is_allowed("anything", Containers::DELL)
        );
        assert!(!is_allowed("dell-up2718q", Containers::UP3218K) && !is_allowed("", Containers::UP3218K));
        assert!(!is_allowed("dell-up3218k", Containers { bitmaps: 0x0817, strings: 0x0827 }));
        assert!(!is_allowed("dell-up3218k", Containers { bitmaps: 0x0811, strings: 0x0820 }));
        assert!(is_allowed("samsung-odyssey-g5", Containers::SAMSUNG));
        assert!(!is_allowed("dell-up3218k", Containers::SAMSUNG) && !is_allowed("ktc-m27p20p", Containers::SAMSUNG));
    }
}
