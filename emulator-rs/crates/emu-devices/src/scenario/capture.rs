//! The capture-engine rows of an HDMI row, from the spec's `capture_engine` section (spec 1.1.0): the shape of the
//! `DisplayPort` 4K60 row moved to the capture base of the HDMI port and scaled to the mode. Every number is [I] or [U]:
//! the capture counters of a real HDMI source were never read (spec `cannot_derive` M1); these are the smallest values
//! that make the firmware's own comparisons pass for the `DisplayPort` row, scaled by the mode.

use super::modes::Mode;
use super::specparts::CaptureSpec;

/// The capture rows `(byte, value)` for `mode` at capture base `base`. `pixel_factor` is the pixels per capture clock (the
/// spec's pixel-mode register decides it: code 0 is 4).
#[must_use]
pub(super) fn rows(spec: &CaptureSpec, mode: Mode, base: u32, pixel_factor: u32) -> Vec<(u32, u8)> {
    let mut out = Vec::new();
    for f in spec.fields.iter().filter(|f| f.rule != "latch" && f.blocks.iter().any(|b| b == "HDMI")) {
        let value = match f.rule.as_str() {
            "vtotal" => mode.vtotal,
            "vactive-1" => mode.height.saturating_sub(1),
            "hactive/pixel_factor-1" => (mode.width / pixel_factor.max(1)).saturating_sub(1),
            "htotal-1" => mode.htotal.saturating_sub(1),
            "htotal/pixel_factor-1" => (mode.htotal / pixel_factor.max(1)).saturating_sub(1),
            _ => f.value,
        };
        // value is u32: a width past 4 bytes would shift by 32+ and, past debug's panic, wrap back to byte 0 in release.
        out.extend((0..f.bytes.min(4)).map(|k| (base + f.offset + k, (value >> (8 * k)) as u8)));
    }
    out
}

/// The bytes of the capture block of a port of class `class` (`HDMI` or `DP`) that are firmware configuration (rule
/// `latch`): documented, the latch answers.
#[must_use]
pub(super) fn latch_bytes(spec: &CaptureSpec, class: &str, base: u32) -> Vec<u32> {
    spec.fields
        .iter()
        .filter(|f| f.rule == "latch" && f.blocks.iter().any(|b| b == class))
        .flat_map(|f| (0..f.bytes).map(move |k| base + f.offset + k))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::super::spec::Spec;
    use super::*;

    fn get(r: &[(u32, u8)], a: u32) -> Option<u8> {
        r.iter().find(|x| x.0 == a).map(|x| x.1)
    }

    #[test]
    fn the_4k_mode_reproduces_the_displayport_rows() {
        let spec = Spec::embedded().unwrap();
        let mode = Mode { width: 3840, height: 2160, vtotal: 2250, htotal: 4400 };
        let moved = rows(&spec.capture, mode, 0xA026_0800, 4);
        let dp = crate::inputsignal::displayport_4k60();
        // every byte of the DisplayPort shape except the h total, which since spec 1.2.1 follows the pixel factor
        for r in dp.iter().filter(|r| (0xA026_0800..=0xA026_08FF).contains(&r.address) && r.address & !1 != 0xA026_08A0)
        {
            assert_eq!(get(&moved, r.address), Some(r.value), "{:#x}", r.address);
        }
        assert_eq!(
            (get(&moved, 0xA026_08A0), get(&moved, 0xA026_08A1)),
            (Some(0x4B), Some(0x04)),
            "4400 / 4 - 1 = 1099 (the DisplayPort overlay's 4399 is the MSA-based shape)"
        );
    }

    #[test]
    fn a_1080p_mode_is_the_firmwares_own_numbers_at_factor_1() {
        let spec = Spec::embedded().unwrap();
        let mode = Mode { width: 1920, height: 1080, vtotal: 1125, htotal: 2200 };
        let r = rows(&spec.capture, mode, 0xA026_1400, 1);
        let at = |off: u32| get(&r, 0xA026_1400 + off);
        assert_eq!((at(0x7C), at(0x7D)), (Some(1125u32 as u8), Some((1125u32 >> 8) as u8)));
        assert_eq!((at(0x54), at(0x55)), (Some(1919u32 as u8), Some((1919u32 >> 8) as u8)), "1920 / 1 - 1: width 1920");
        assert_eq!((at(0x50), at(0x51)), (Some(1079u32 as u8), Some((1079u32 >> 8) as u8)));
        assert_eq!((at(0xA0), at(0xA1)), (Some(0x97), Some(0x08)), "htotal 2200 is served as 2199");
        assert_eq!((at(0x80), at(0x81)), (Some(0x00), Some(0x82)), "h period as the DP row, not scaled");
    }

    #[test]
    fn a_ratio40_4k_mode_halves_the_h_rows_for_factor_2() {
        let spec = Spec::embedded().unwrap();
        let mode = Mode { width: 3840, height: 2160, vtotal: 2250, htotal: 4400 };
        let r = rows(&spec.capture, mode, 0xA026_1400, 2);
        let at = |off: u32| get(&r, 0xA026_1400 + off);
        assert_eq!((at(0x54), at(0x55)), (Some(1919u32 as u8), Some((1919u32 >> 8) as u8)), "3840 / 2 - 1");
        assert_eq!(
            (at(0xA0), at(0xA1)),
            (Some(0x97), Some(0x08)),
            "4400 / 2 - 1 = 2199: the firmware reads (2199 + 1) * 2 - 1"
        );
    }
}
