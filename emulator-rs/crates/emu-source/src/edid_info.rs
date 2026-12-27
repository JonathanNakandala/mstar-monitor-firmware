//! Reading an EDID back for `emu source edid`: block counts, checksum status, the timings it declares, the CTA-861 data
//! blocks that matter to a source (VIC list, HDMI vendor block present, HDR and colorimetry blocks, YCbCr flags) and
//! the DisplayID extension presence. Nothing identifying is read out: no manufacturer id, product code, serial or name.

// Prose names (DisplayID) are not code.
#![allow(clippy::doc_markdown)]

use crate::edid::block_checksum_ok;

/// What an EDID declares (no identifying strings).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct EdidInfo {
    /// Bytes.
    pub bytes: usize,
    /// Whole 128 byte blocks.
    pub blocks: usize,
    /// The 8 byte header is right.
    pub header_ok: bool,
    /// `major.minor` of the base block.
    pub version: String,
    /// Extension count byte of the base block (offset 126).
    pub declared_extensions: u8,
    /// Per block: the checksum sums to 0.
    pub checksums: Vec<bool>,
    /// Detailed timings of every block: `1920x1080 60.00 Hz 148500 kHz`.
    pub timings: Vec<String>,
    /// Extension tags found (`0x02` CTA-861, `0x70` DisplayID).
    pub extension_tags: Vec<u8>,
    /// CTA video identification codes of the video data block (the native flag bit stripped).
    pub vics: Vec<u8>,
    /// The CTA data blocks found, by name.
    pub cta_blocks: Vec<&'static str>,
    /// CTA basic flags: YCbCr 4:4:4 and 4:2:2.
    pub ycbcr: (bool, bool),
}

impl EdidInfo {
    /// True when the header, the extension count and every checksum are right.
    #[must_use]
    pub fn valid(&self) -> bool {
        self.header_ok
            && self.blocks > 0
            && self.bytes.is_multiple_of(128)
            && usize::from(self.declared_extensions) + 1 == self.blocks
            && self.checksums.iter().all(|c| *c)
    }

    /// The report lines, no vendor strings.
    #[must_use]
    pub fn lines(&self) -> Vec<String> {
        let ok = |b: bool| if b { "ok" } else { "bad" };
        let sums: Vec<&str> = self.checksums.iter().map(|c| ok(*c)).collect();
        let mut out = vec![
            format!("{} bytes, {} blocks, extension count byte {}", self.bytes, self.blocks, self.declared_extensions),
            format!("header {}, version {}, checksums [{}]", ok(self.header_ok), self.version, sums.join(", ")),
        ];
        out.extend(self.timings.iter().map(|t| format!("detailed timing {t}")));
        if !self.extension_tags.is_empty() {
            let tags: Vec<String> = self.extension_tags.iter().map(|t| format!("{t:#04x}")).collect();
            out.push(format!("extension tags {}", tags.join(", ")));
        }
        if !self.vics.is_empty() {
            out.push(format!("CTA VICs {:?}", self.vics));
        }
        if !self.cta_blocks.is_empty() {
            out.push(format!("CTA data blocks {}", self.cta_blocks.join(", ")));
        }
        out.push(format!("YCbCr 4:4:4 {}, 4:2:2 {}", self.ycbcr.0, self.ycbcr.1));
        out
    }
}

fn dtd(d: &[u8]) -> Option<String> {
    let clock = u32::from(u16::from_le_bytes([*d.first()?, *d.get(1)?])) * 10;
    if clock == 0 {
        return None;
    }
    let at = |i: usize| u32::from(d.get(i).copied().unwrap_or(0));
    let (ha, hb) = (at(2) | (at(4) >> 4) << 8, at(3) | (at(4) & 15) << 8);
    let (va, vb) = (at(5) | (at(7) >> 4) << 8, at(6) | (at(7) & 15) << 8);
    let frame = f64::from(ha + hb) * f64::from(va + vb);
    let hz = if frame == 0.0 { 0.0 } else { f64::from(clock) * 1000.0 / frame };
    Some(format!("{ha}x{va} {hz:.2} Hz {clock} kHz"))
}

fn cta(block: &[u8], info: &mut EdidInfo) {
    let end = usize::from(block.get(2).copied().unwrap_or(0)).clamp(4, 128);
    let flags = block.get(3).copied().unwrap_or(0);
    info.ycbcr = (flags & 0x20 != 0, flags & 0x10 != 0);
    let mut at = 4;
    while at < end {
        let head = block.get(at).copied().unwrap_or(0);
        let (tag, len) = (head >> 5, usize::from(head & 31));
        let body = block.get(at + 1..at + 1 + len).unwrap_or(&[]);
        match (tag, body.first()) {
            (2, _) => {
                info.cta_blocks.push("video");
                info.vics.extend(body.iter().map(|v| if (129..=192).contains(v) { v & 0x7F } else { *v }));
            }
            (3, _) if body.starts_with(&[0x03, 0x0C, 0x00]) => info.cta_blocks.push("hdmi vendor"),
            (3, _) => info.cta_blocks.push("vendor"),
            (7, Some(6)) => info.cta_blocks.push("hdr static metadata"),
            (7, Some(5)) => info.cta_blocks.push("colorimetry"),
            (7, _) => info.cta_blocks.push("extended"),
            (1, _) => info.cta_blocks.push("audio"),
            (4, _) => info.cta_blocks.push("speaker"),
            _ => info.cta_blocks.push("other"),
        }
        at += 1 + len;
    }
    let mut at = end;
    while let Some(d) = block.get(at..at + 18).filter(|d| d.first() != Some(&0)) {
        info.timings.extend(dtd(d));
        at += 18;
    }
}

/// Reads an EDID of any length (a short or damaged one gives an invalid result, never an error).
#[must_use]
pub fn inspect(edid: &[u8]) -> EdidInfo {
    let mut info = EdidInfo { bytes: edid.len(), blocks: edid.len() / 128, ..EdidInfo::default() };
    info.header_ok = edid.get(..8) == Some(&[0, 255, 255, 255, 255, 255, 255, 0]);
    info.version = match edid.get(18..20) {
        Some([major, minor]) => format!("{major}.{minor}"),
        _ => "?".to_owned(),
    };
    info.declared_extensions = edid.get(126).copied().unwrap_or(0);
    info.checksums = edid.chunks(128).map(|c| c.len() == 128 && block_checksum_ok(c)).collect();
    if let Some(base) = edid.get(..128) {
        for at in [54, 72, 90, 108] {
            info.timings.extend(base.get(at..at + 18).and_then(dtd));
        }
    }
    for block in edid.chunks(128).skip(1).filter(|b| b.len() == 128) {
        let tag = block.first().copied().unwrap_or(0);
        info.extension_tags.push(tag);
        if tag == 0x02 {
            cta(block, &mut info);
        }
    }
    info
}
