//! The JSON of one EDID and one recognition table. No serial value is ever written.

use crate::edid::Edid;
use crate::mode::{Mode, distinct, name};
use crate::timing::Table;
use serde_json::{Value, json};

fn timing(m: &Mode) -> Value {
    json!({
        "width": m.width, "height": m.height, "refresh_hz": m.refresh, "interlaced": m.interlaced, "from": m.from,
        "vic": m.vic, "pixel_clock_khz": m.clock_khz, "ycbcr420": m.ycbcr420,
    })
}

/// One EDID.
#[must_use]
pub fn edid(e: &Edid) -> Value {
    let (b, c) = (&e.base, &e.cta);
    let modes = e.modes();
    let list = distinct(&modes);
    json!({
        "length": e.length,
        "expected_length": e.expected_length,
        "sha256_serial_zeroed": e.sha256_no_serial,
        "checksums_ok": e.checksums_ok,
        "version": b.version,
        "manufacturer": b.manufacturer,
        "product": format!("{:#06x}", b.product),
        "week": b.week,
        "year": b.year,
        "name": b.name,
        "serial": b.serial_kind,
        "continuous_frequency": b.continuous,
        "range_limits": b.range.as_ref().map(|r| json!({
            "v_hz": [r.v_hz.0, r.v_hz.1], "h_khz": [r.h_khz.0, r.h_khz.1], "max_pixel_clock_mhz": r.max_clock_mhz })),
        "extension_tags": e.extension_tags,
        "cta_revision": (c.revision > 0).then_some(c.revision),
        "ycbcr444": c.ycbcr.0,
        "ycbcr422": c.ycbcr.1,
        "hdmi_vendor_block": c.hdmi,
        "max_tmds_mhz": c.max_tmds_mhz.1.or(c.max_tmds_mhz.0),
        "amd_vrr_hz": c.amd_vrr_hz.map(|(a, z)| [a, z]),
        "colorimetry": c.colorimetry,
        "hdr": c.hdr.as_ref().map(|h| json!({
            "eotf": h.eotf, "max_nits": h.max_nits, "frame_average_nits": h.avg_nits, "min_nits": h.min_nits })),
        "tiled": e.displayid.tiled.map(|(n, px)| json!({"tiles": [n.0, n.1], "tile_pixels": [px.0, px.1]})),
        "timings": modes.iter().map(timing).collect::<Vec<_>>(),
        "modes": list.iter().map(|(k, only)| if *only { format!("{} (4:2:0 only)", name(*k)) } else { name(*k) }).collect::<Vec<_>>(),
        "not_decoded": e.undecoded(),
    })
}

/// The recognition table (without its place in one image).
#[must_use]
pub fn table(t: &Table) -> Value {
    json!({
        "records": t.records.iter().map(|r| json!({
            "mode_id": r.id,
            "width": r.size.map(|s| s.0), "height": r.size.map(|s| s.1),
            "refresh_hz": r.v_hz, "line_khz": r.h_khz, "h_total": r.total.0, "v_total": r.total.1,
            "interlaced": r.interlaced, "self_consistent": r.consistent,
        })).collect::<Vec<_>>()
    })
}
