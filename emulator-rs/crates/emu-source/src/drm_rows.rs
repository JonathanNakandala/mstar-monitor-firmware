//! The rows that serve the DRM InfoFrame (HDR static metadata) of a source the way the Dell firmware reads it (from
//! the finding): `hdr_metadata_sanitise` accepts the metadata only when the EOTF byte of its parsed struct is PQ or
//! HLG, so the EOTF has to sit at the byte the firmware's packet reader fetches it from.
//!
//! * HDMI: the receiver window is read with a register-pair byte swap (`0x23ec02`): window byte `k` is buffer byte `k ^ 1`,
//!   and the buffer is `[version, length, checksum, PB1..PB26]`, so the EOTF is window byte 2, at `0xa02e6384` on
//!   receiver 0 and `0xa02e6784` on receiver 1, and the checksum is window byte 3 [C: run].
//! * DisplayPort (`dprx_packet_hdr_read`): a straight window, two header bytes then `PB1..PB26`, EOTF at `0xa02c5044` on
//!   rx 1 (page base `0xa02c4e40 + 0x200 * rx`) [C: run].
//!
//! Values are the public CTA-861-G ones of [`DrmParams::bt2020`]; the window layout is [C], the values [I].

// Prose names of packets (InfoFrame, DisplayPort) are not code.
#![allow(clippy::doc_markdown)]

use crate::dp::{Row, Tag};
use crate::hdmi::window_byte;
use crate::hdmi_pkt::{DrmParams, InfoFrame, drm};
use crate::signal::Hdr;

/// The DRM InfoFrame a source's HDR flag asks for: PQ for `hdr10`, HLG for `hlg`, none otherwise.
#[must_use]
pub fn drm_frame(hdr: Hdr) -> Option<InfoFrame> {
    let eotf = match hdr {
        Hdr::Hdr10 => 2,
        Hdr::Hlg => 3,
        Hdr::None | Hdr::DolbyVisionFlag => return None,
    };
    Some(drm(&DrmParams::bt2020(eotf)))
}

/// The HDMI window rows of `frame` at window base `base`: window byte `k` holds buffer byte `k ^ 1` of
/// `[version, length, checksum, PB1..]`.
#[must_use]
pub fn hdmi_drm_rows(base: u32, frame: &InfoFrame) -> Vec<Row> {
    let mut buffer = vec![frame.version, frame.length(), frame.checksum()];
    buffer.extend_from_slice(&frame.payload);
    let what = "DRM InfoFrame window, firmware pair-swapped order (EOTF at window byte 2)";
    let count = u32::try_from(buffer.len().next_multiple_of(2)).unwrap_or(0); // the last pair is half empty
    (0..count)
        .filter_map(|k| {
            let value = *buffer.get(usize::try_from(k ^ 1).ok()?)?;
            Some(Row { address: window_byte(base, k), value, tag: Tag::I, what })
        })
        .collect()
}

/// The DisplayPort packet page rows of `frame` on receiver `rx`: two header bytes (0, 1) then `PB1..PB26`, laid out as the
/// receiver pairs (`window_byte`).
#[must_use]
pub fn dp_drm_rows(rx: u32, frame: &InfoFrame) -> Vec<Row> {
    let base = 0xA02C_4E40 + 0x200 * rx;
    let what = "DP DRM packet page: two header bytes, then PB1..PB26 (EOTF at window byte 2)";
    let bytes = [&[0u8, 1][..], &frame.payload].concat();
    (0u32..)
        .zip(&bytes)
        .map(|(k, value)| Row { address: window_byte(base, k), value: *value, tag: Tag::I, what })
        .collect()
}
