//! Timing tables: CTA-861 video identification codes and VESA DMT ids. Standard numbers only (names, totals, porches,
//! sync widths, pixel clock in kHz, sync polarity); no vendor text. [C for the public tables; none is a measurement]

use crate::timing::Timing;

/// One table row: id, name, hactive, hfront, hsync, htotal, vactive, vfront, vsync, vtotal, clock kHz, positive sync.
type Def = (u32, &'static str, u32, u32, u32, u32, u32, u32, u32, u32, u32, bool);

/// CTA-861 progressive formats: VIC, name, then the timing numbers.
const CTA: &[Def] = &[
    (1, "640x480p60", 640, 16, 96, 800, 480, 10, 2, 525, 25_175, false),
    (4, "720p60", 1280, 110, 40, 1650, 720, 5, 5, 750, 74_250, true),
    (16, "1080p60", 1920, 88, 44, 2200, 1080, 4, 5, 1125, 148_500, true),
    (31, "1080p50", 1920, 528, 44, 2640, 1080, 4, 5, 1125, 148_500, true),
    (32, "1080p24", 1920, 638, 44, 2750, 1080, 4, 5, 1125, 74_250, true),
    (93, "2160p24", 3840, 1276, 88, 5500, 2160, 8, 10, 2250, 297_000, true),
    (94, "2160p25", 3840, 1056, 88, 5280, 2160, 8, 10, 2250, 297_000, true),
    (95, "2160p30", 3840, 176, 88, 4400, 2160, 8, 10, 2250, 297_000, true),
    (96, "2160p50", 3840, 1056, 88, 5280, 2160, 8, 10, 2250, 594_000, true),
    (97, "2160p60", 3840, 176, 88, 4400, 2160, 8, 10, 2250, 594_000, true),
];

/// VESA DMT ids (the one byte id of the standard).
const DMT: &[Def] = &[
    (0x04, "640x480p60", 640, 16, 96, 800, 480, 10, 2, 525, 25_175, false),
    (0x09, "800x600p60", 800, 40, 128, 1056, 600, 1, 4, 628, 40_000, true),
    (0x10, "1024x768p60", 1024, 24, 136, 1344, 768, 3, 6, 806, 65_000, false),
    (0x23, "1280x1024p60", 1280, 48, 112, 1688, 1024, 1, 3, 1066, 108_000, true),
    (0x52, "1080p60", 1920, 88, 44, 2200, 1080, 4, 5, 1125, 148_500, true),
    (0x55, "720p60", 1280, 110, 40, 1650, 720, 5, 5, 750, 74_250, true),
];

fn timing(prefix: &str, d: &Def) -> Timing {
    let (id, name, hactive, hfront, hsync, htotal, vactive, vfront, vsync, vtotal, pixel_clock_khz, pos) = *d;
    Timing {
        name: format!("{prefix}:{id} {name}"),
        hactive,
        hfront,
        hsync,
        htotal,
        vactive,
        vfront,
        vsync,
        vtotal,
        pixel_clock_khz,
        interlaced: false,
        hsync_positive: pos,
        vsync_positive: pos,
    }
}

/// The CTA-861 format with this VIC.
pub(crate) fn cta(vic: u32) -> Option<Timing> {
    CTA.iter().find(|d| d.0 == vic).map(|d| timing("cta", d))
}

/// The DMT format with this id.
pub(crate) fn dmt(id: u32) -> Option<Timing> {
    DMT.iter().find(|d| d.0 == id).map(|d| timing("dmt", d))
}

/// The VICs of the CTA table.
#[must_use]
pub fn cta_vics() -> Vec<u32> {
    CTA.iter().map(|d| d.0).collect()
}

/// The ids of the DMT table.
#[must_use]
pub fn dmt_ids() -> Vec<u32> {
    DMT.iter().map(|d| d.0).collect()
}
