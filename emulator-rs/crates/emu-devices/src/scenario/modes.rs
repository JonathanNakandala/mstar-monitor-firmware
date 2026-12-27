//! Video modes by CTA-861 VIC (a public standard table, the only table here that is not read from the spec): the vertical
//! size of the capture window follows from the VIC the AVI InfoFrame carries.

/// Timing of a mode.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Mode {
    /// Active pixels per line.
    pub width: u32,
    /// Active lines.
    pub height: u32,
    /// Total lines per frame.
    pub vtotal: u32,
    /// Total pixels per line (CTA-861).
    pub htotal: u32,
}

/// The mode of a VIC the spec's rows use: 16 (1080p60), 95 (2160p30), 97 (2160p60) [C: CTA-861].
#[must_use]
pub fn mode_of_vic(vic: u8) -> Option<Mode> {
    match vic {
        16 => Some(Mode { width: 1920, height: 1080, vtotal: 1125, htotal: 2200 }),
        95 | 97 => Some(Mode { width: 3840, height: 2160, vtotal: 2250, htotal: 4400 }),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_vics_of_the_rows_have_modes() {
        assert_eq!(mode_of_vic(16).map(|m| m.vtotal), Some(1125));
        assert_eq!(mode_of_vic(0x61), mode_of_vic(97));
        assert!(mode_of_vic(0x5F).is_some());
        assert!(mode_of_vic(0).is_none());
    }
}
