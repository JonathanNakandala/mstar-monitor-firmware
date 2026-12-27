//! HDMI packet builders from the public formats (CTA-861-G InfoFrames, HDMI 1.4b general control packet): AVI, general
//! control (GCP), dynamic range and mastering (DRM, the HDR static metadata InfoFrame), source product description (SPD)
//! and the audio InfoFrame. Pure byte arithmetic; the receiver rows that serve them are in `hdmi`.
//!
//! An InfoFrame is `type, version, length, checksum, PB1..PBn`; the checksum makes the sum of every byte 0 mod 256. The
//! window a receiver exposes holds `PB1..PBn` (no header, no checksum). Packet ECC (BCH) is hardware and not modelled.

// Prose names of packets (InfoFrame) are not code.
#![allow(clippy::doc_markdown)]

use crate::signal::{Colorimetry, Format, Range};

/// One InfoFrame: type code, version and the payload bytes `PB1..PBn`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct InfoFrame {
    /// Packet type (`0x82` AVI, `0x83` SPD, `0x84` audio, `0x87` DRM).
    pub kind: u8,
    /// Version.
    pub version: u8,
    /// `PB1..PBn`; the length byte of the header is its length.
    pub payload: Vec<u8>,
}

impl InfoFrame {
    /// The checksum byte (`PB0`): the value that makes header, checksum and payload sum to 0 mod 256.
    #[must_use]
    pub fn checksum(&self) -> u8 {
        let sum = self
            .payload
            .iter()
            .fold(self.kind.wrapping_add(self.version).wrapping_add(self.length()), |a, b| a.wrapping_add(*b));
        0u8.wrapping_sub(sum)
    }

    /// The length byte of the header.
    #[must_use]
    pub fn length(&self) -> u8 {
        u8::try_from(self.payload.len()).unwrap_or(u8::MAX)
    }

    /// The whole frame: header (3 bytes), checksum, payload.
    #[must_use]
    pub fn bytes(&self) -> Vec<u8> {
        let mut out = vec![self.kind, self.version, self.length(), self.checksum()];
        out.extend_from_slice(&self.payload);
        out
    }
}

/// What an AVI InfoFrame carries (the fields a source state has).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AviParams {
    /// Pixel format (`Y1Y0`).
    pub format: Format,
    /// Colorimetry (`C1C0`, `EC2..0`).
    pub colorimetry: Colorimetry,
    /// Quantization (`Q1Q0` for RGB, `YQ1YQ0` for YCbCr).
    pub range: Range,
    /// Video identification code (0 for none; at most 127 in version 2).
    pub vic: u8,
}

fn colorimetry_fields(p: AviParams) -> (u8, u8) {
    let rgb = p.format == Format::Rgb;
    match (p.colorimetry, rgb) {
        (Colorimetry::Bt601, false) => (1, 0),
        (Colorimetry::Bt709, false) => (2, 0),
        (Colorimetry::Bt601 | Colorimetry::Bt709 | Colorimetry::Srgb, true) => (0, 0),
        (Colorimetry::Srgb, false) => (3, 2),     // sYCC601
        (Colorimetry::AdobeRgb, true) => (3, 4),  // opRGB
        (Colorimetry::AdobeRgb, false) => (3, 3), // opYCC601
        (Colorimetry::Bt2020, _) => (3, 6),       // BT.2020 RGB or YCC
    }
}

/// The AVI InfoFrame, version 2, 13 payload bytes: `PB1` `Y1Y0` (bits 6:5; `A0`, bars and scan are 0), `PB2` `C1C0`
/// (bits 7:6; picture and active-format aspect are 0), `PB3` `EC` (bits 6:4) and `Q` (bits 3:2), `PB4` the VIC, `PB5`
/// `YQ` (bits 7:6; pixel repetition 0), the bar fields 0.
#[must_use]
pub fn avi(p: &AviParams) -> InfoFrame {
    let y = match p.format {
        Format::Rgb => 0,
        Format::Ycbcr422 => 1,
        Format::Ycbcr444 => 2,
        Format::Ycbcr420 => 3,
    };
    let (c, ec) = colorimetry_fields(*p);
    let rgb = p.format == Format::Rgb;
    let q = match (rgb, p.range) {
        (true, Range::Limited) => 1,
        (true, Range::Full) => 2,
        _ => 0,
    };
    let yq = u8::from(!rgb && p.range == Range::Full);
    let payload = vec![y << 5, c << 6, ec << 4 | q << 2, p.vic, yq << 6, 0, 0, 0, 0, 0, 0, 0, 0];
    InfoFrame { kind: 0x82, version: 2, payload }
}

/// The colour-depth nibble `CD3..CD0` of the general control packet for a bit depth: 0 (not indicated) for 8 bit and
/// anything the packet cannot name, 5 for 10, 6 for 12, 7 for 16 [C: HDMI 1.4b table; that the
/// receiver byte holds it: the firmware's pixel clock routine].
#[must_use]
pub const fn cd_of_depth(depth: u8) -> u8 {
    match depth {
        10 => 5,
        12 => 6,
        16 => 7,
        _ => 0,
    }
}

/// The bits per component a `CD` nibble means: 0 and 4 are 8 bit, 5 is 10, 6 is 12, 7 is 16; other values are `None`.
#[must_use]
pub const fn depth_of_cd(cd: u8) -> Option<u8> {
    match cd & 0xF {
        0 | 4 => Some(8),
        5 => Some(10),
        6 => Some(12),
        7 => Some(16),
        _ => None,
    }
}

/// `SB0` and `SB1` of the general control packet: `Set_AVMUTE` (bit 0; neither it nor `Clear_AVMUTE`, bit 4, means "no
/// change") and the colour depth nibble. These two bytes are what the receiver window holds.
#[must_use]
pub fn gcp_window(depth: u8, avmute: bool) -> [u8; 2] {
    [u8::from(avmute), cd_of_depth(depth)]
}

/// The general control packet as sent: header `0x03, 0, 0` and four subpackets of seven bytes (only `SB0` and `SB1` of the
/// first are used).
#[must_use]
pub fn gcp(depth: u8, avmute: bool) -> Vec<u8> {
    let mut out = vec![0x03, 0, 0];
    out.extend_from_slice(&gcp_window(depth, avmute));
    out.resize(3 + 4 * 7, 0);
    out
}

/// What the dynamic range and mastering InfoFrame carries (CTA-861.3 static metadata type 1).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DrmParams {
    /// EOTF: 0 SDR, 1 traditional HDR gamma, 2 ST 2084 (PQ), 3 HLG.
    pub eotf: u8,
    /// Display primaries (R, G, B) in units of 0.00002.
    pub primaries: [(u16, u16); 3],
    /// White point in units of 0.00002.
    pub white: (u16, u16),
    /// Maximum display mastering luminance, cd/m2.
    pub max_luminance: u16,
    /// Minimum display mastering luminance, units of 0.0001 cd/m2.
    pub min_luminance: u16,
    /// Maximum content light level, cd/m2.
    pub max_cll: u16,
    /// Maximum frame-average light level, cd/m2.
    pub max_fall: u16,
}

impl DrmParams {
    /// BT.2020 primaries and a D65 white point (public values), 1000 cd/m2 peak, 0.005 cd/m2 black, `MaxCLL` 1000,
    /// `MaxFALL` 400, with the given EOTF.
    #[must_use]
    pub const fn bt2020(eotf: u8) -> Self {
        Self {
            eotf,
            primaries: [(35400, 14600), (8500, 39850), (6550, 2300)],
            white: (15635, 16450),
            max_luminance: 1000,
            min_luminance: 50,
            max_cll: 1000,
            max_fall: 400,
        }
    }
}

/// The DRM InfoFrame, version 1, 26 payload bytes: `PB1` EOTF, `PB2` descriptor id 0 (type 1), `PB3..PB26` the little-endian
/// words primaries (x, y per colour), white point, peak, black, `MaxCLL`, `MaxFALL`.
#[must_use]
pub fn drm(p: &DrmParams) -> InfoFrame {
    let mut payload = vec![p.eotf & 7, 0];
    let words = p.primaries.iter().flat_map(|c| [c.0, c.1]).chain([
        p.white.0,
        p.white.1,
        p.max_luminance,
        p.min_luminance,
        p.max_cll,
        p.max_fall,
    ]);
    words.for_each(|w| payload.extend_from_slice(&w.to_le_bytes()));
    InfoFrame { kind: 0x87, version: 1, payload }
}

/// The SPD InfoFrame, version 1, 25 payload bytes: `PB1..PB8` vendor name, `PB9..PB24` product description (ASCII, zero
/// padded, cut when longer), `PB25` source information (0 unknown, 1 digital STB, 8 game, 9 PC general ...).
#[must_use]
pub fn spd(vendor: &str, product: &str, source_info: u8) -> InfoFrame {
    let text = |t: &str, n: usize| -> Vec<u8> {
        let mut v: Vec<u8> = t.bytes().filter(u8::is_ascii).take(n).collect();
        v.resize(n, 0);
        v
    };
    let payload = [text(vendor, 8), text(product, 16), vec![source_info]].concat();
    InfoFrame { kind: 0x83, version: 1, payload }
}

/// The variable refresh SPD of the AMD vendor layout: `PB1..PB3` the OUI 00001A as sent (`1A 00 00`), `PB4` and `PB5`
/// reserved (0), `PB6` flags (bit 0 supported, bit 1 enabled, bit 2 active), `PB7` and `PB8` the minimum and maximum
/// refresh in Hz; the rest zero. The OUI is the public vendor id; the flag layout is the one the public driver sources use.
#[must_use]
pub fn vrr_spd(min_hz: u8, max_hz: u8, enabled: bool, active: bool) -> InfoFrame {
    let flags = 1 | u8::from(enabled) << 1 | u8::from(active) << 2;
    let mut payload = vec![0x1A, 0, 0, 0, 0, flags, min_hz, max_hz];
    payload.resize(25, 0);
    InfoFrame { kind: 0x83, version: 1, payload }
}

/// The audio InfoFrame, version 1, 10 payload bytes: `PB1` coding type (bits 7:4) and channel count (bits 2:0, 0 means
/// "refer to the stream header"), the rest 0. `coding_type` 1 is LPCM, 2 AC-3.
#[must_use]
pub fn audio_if(coding_type: u8, channel_count_code: u8) -> InfoFrame {
    let mut payload = vec![(coding_type & 0xF) << 4 | (channel_count_code & 7)];
    payload.resize(10, 0);
    InfoFrame { kind: 0x84, version: 1, payload }
}
