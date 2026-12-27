//! A modeled source on the Custom menu stack: plugging with register rows of its own, HDR static metadata, and reading
//! what the HDR block's download buffer holds.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::events::Schedule;
use emu_source::{SourceFile, embedded_map, lower_events};
use serde_json::{Value, json};

use crate::custom_menu_support::*;

/// 3840 x 2160 at 59.997 Hz with reduced blanking: stock's own frame length (2222 lines).
pub const UHD_RB: &str =
    r#"{"timing":{"hactive":3840,"vactive":2160,"htotal":4000,"vtotal":2222,"pixel_clock_khz":533250}}"#;
/// HDR10 in a BT.2020 container, CTA timing.
pub const HDR10: &str = r#"{"timing":"cta:97","hdr":"hdr10","colorimetry":"bt2020"}"#;
/// `DisplayPort` dynamic range and mastering packet of receiver 1.
const DRM_BASE: u32 = 0xA02C_5040;
/// The download buffer's first 512 records, 32 bytes each: LUT 0 is a 19-bit float at bit 28.
const DOWNLOAD: u32 = 0x80CA_5000;
pub const LUT_FULL: u32 = 0xFFF0_0000;
pub const P3: [(u16, u16); 3] = [(34000, 16000), (13250, 34500), (7500, 3000)];
pub const BT2020: [(u16, u16); 3] = [(35400, 14600), (8500, 39850), (6550, 2300)];

/// The register rows of an HDR10 metadata packet.
pub fn metadata(primaries: [(u16, u16); 3], mastering: u16, max_cll: u16, max_fall: u16) -> Vec<(u32, u8)> {
    let words = primaries.iter().flat_map(|c| [c.0, c.1]).chain([15635, 16450, mastering, 50, max_cll, max_fall]);
    let data: Vec<u8> = [0, 1, 2, 0].into_iter().chain(words.flat_map(u16::to_le_bytes)).collect();
    (0_u32..).zip(data).map(|(k, v)| (DRM_BASE + 2 * k - (k & 1), v)).collect()
}

/// Attaches a plug of `signal` on `dp1` now, with `extra` register rows in place of the source model's.
pub fn plug(k: &mut Keys, signal: &str, extra: &[(u32, u8)]) {
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"dell-up2718q","devices":{{"d":{{"kind":"pc","link":"dp"}}}},"ports":{{"dp1":"d"}},
        "signals":{{"s":{signal}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"dp1","signal":"s"}}]}}"#
    );
    let file = SourceFile::parse(&text).unwrap();
    let map = embedded_map(&file.board).unwrap().unwrap();
    let mut events: Value = serde_json::from_str(&lower_events(&file, &map).unwrap().events_json(&map.board)).unwrap();
    if !extra.is_empty() {
        for entry in events["events"].as_array_mut().unwrap().iter_mut().filter(|e| e["rows"].is_array()) {
            let rows = entry["rows"].as_array_mut().unwrap();
            rows.retain(|r| !extra.iter().any(|&(at, _)| r[0] == json!(at)));
            rows.extend(extra.iter().map(|&(at, value)| json!([at, value])));
        }
    }
    let schedule = Schedule::parse(&events.to_string(), &k.run.m.board().id, &k.run.m.board().events).unwrap();
    k.run.m.attach_events(&schedule).unwrap();
}

/// A power-on with the source plugged, up to the Custom screen with the master on.
pub fn custom_with(monitor: &Monitor, signal: &str, extra: &[(u32, u8)]) -> Keys {
    let mut k = Keys::power_on(monitor);
    plug(&mut k, signal, extra);
    k.go("wait 95000");
    k.tap("ok", 2);
    enter(&mut k);
    select(&mut k, MASTER);
    k
}

/// LUT 0 as the firmware last downloaded it.
pub fn lut(k: &mut Keys) -> Vec<u32> {
    k.go("wait 8000");
    let bytes = k.run.m.read_memory(DOWNLOAD, 512 * 32).unwrap();
    bytes
        .as_chunks::<32>()
        .0
        .iter()
        .map(|r| {
            let field = u32::from_le_bytes([r[3], r[4], r[5], r[6]]) >> 4 & 0x7_ffff;
            (field >> 5) << (field & 31)
        })
        .collect()
}

/// `a` nowhere above `b` (one step of the 19-bit float is allowed).
pub fn never_above(a: &[u32], b: &[u32]) -> bool {
    a.iter().zip(b).all(|(&a, &b)| a <= b.saturating_add(b >> 12))
}
