//! The CTA-861 extension block: video data blocks, 4:2:0 blocks, HDMI, HDMI Forum and AMD vendor blocks, colorimetry,
//! HDR static metadata and the detailed timings after the data blocks.

use crate::base::detailed;
use crate::bytes::at;
use crate::mode::Mode;
use crate::tables::{hdmi_vic, vic};

/// HDR static metadata data block.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Hdr {
    /// Transfer functions declared.
    pub eotf: Vec<&'static str>,
    /// Desired peak, frame average and minimum in cd/m2, when coded.
    pub max_nits: Option<f64>,
    /// Frame average.
    pub avg_nits: Option<f64>,
    /// Minimum.
    pub min_nits: Option<f64>,
}

/// What the CTA blocks of an EDID say.
#[derive(Clone, Debug, Default)]
pub struct Cta {
    /// Highest CTA revision.
    pub revision: u8,
    /// YCbCr 4:4:4 and 4:2:2.
    pub ycbcr: (bool, bool),
    /// Every mode declared here.
    pub modes: Vec<Mode>,
    /// The HDMI vendor block is present.
    pub hdmi: bool,
    /// Maximum TMDS clock in MHz (HDMI block, then HDMI Forum block).
    pub max_tmds_mhz: (Option<u32>, Option<u32>),
    /// `FreeSync` range of the AMD vendor block.
    pub amd_vrr_hz: Option<(u8, u8)>,
    /// Colorimetry standards.
    pub colorimetry: Vec<&'static str>,
    /// HDR block.
    pub hdr: Option<Hdr>,
    /// Data blocks this decoder does not expand.
    pub undecoded: Vec<String>,
    svds: Vec<u32>,
    map420: Option<Vec<u8>>,
}

fn svd(byte: u8) -> u32 {
    u32::from(if (129..=192).contains(&byte) { byte & 0x7F } else { byte })
}

impl Cta {
    fn push_vic(&mut self, code: u32, from: &'static str, y420: Option<&'static str>) {
        match vic(code) {
            Some((w, h, r, interlaced)) => self.modes.push(Mode {
                vic: Some(code),
                interlaced,
                ycbcr420: y420,
                ..Mode::new(w, h, f64::from(r), from)
            }),
            None => self.undecoded.push(format!("VIC {code}")),
        }
    }

    fn hdmi_block(&mut self, p: &[u8]) {
        self.hdmi = true;
        self.max_tmds_mhz.0 = (at(p, 6) != 0).then(|| u32::from(at(p, 6)) * 5);
        let flags = at(p, 7);
        if flags & 0x20 == 0 {
            return;
        }
        let mut i = 8 + if flags & 0x80 != 0 { 2 } else { 0 } + if flags & 0x40 != 0 { 2 } else { 0 };
        let count = usize::from(at(p, i + 1) >> 5);
        i += 2;
        for code in p.iter().skip(i).take(count) {
            if let Some((w, h, r)) = hdmi_vic(*code) {
                self.modes.push(Mode { vic: Some(u32::from(*code)), ..Mode::new(w, h, f64::from(r), "hdmi-vic") });
            }
        }
    }

    fn extended(&mut self, p: &[u8]) {
        match at(p, 0) {
            0x00 => {}
            0x05 => {
                let names =
                    ["xvYCC601", "xvYCC709", "sYCC601", "opYCC601", "opRGB", "BT2020cYCC", "BT2020YCC", "BT2020RGB"];
                self.colorimetry =
                    names.iter().enumerate().filter(|(k, _)| at(p, 1) >> k & 1 != 0).map(|(_, n)| *n).collect();
            }
            0x06 => {
                let eotf = ["SDR", "HDR-gamma", "PQ", "HLG"]
                    .iter()
                    .enumerate()
                    .filter(|(k, _)| at(p, 1) >> k & 1 != 0)
                    .map(|(_, n)| *n)
                    .collect();
                let nits = |v: u8| (50.0 * 2f64.powf(f64::from(v) / 32.0)).round();
                let max = p.get(3).filter(|v| **v != 0).map(|v| nits(*v));
                let min = max.and_then(|m| {
                    p.get(5).map(|v| (m * (f64::from(*v) / 255.0).powi(2) / 100.0 * 10_000.0).round() / 10_000.0)
                });
                self.hdr = Some(Hdr {
                    eotf,
                    max_nits: max,
                    avg_nits: p.get(4).filter(|v| **v != 0).map(|v| nits(*v)),
                    min_nits: min,
                });
            }
            0x0E => {
                for v in p.iter().skip(1) {
                    self.push_vic(svd(*v), "cta-420-only", Some("only"));
                }
            }
            0x0F => self.map420 = Some(p.iter().skip(1).copied().collect()),
            tag => self.undecoded.push(format!("CTA extended block {tag}")),
        }
    }

    fn data_block(&mut self, tag: u8, p: &[u8]) {
        match tag {
            2 => {
                for v in p {
                    self.svds.push(svd(*v));
                    self.push_vic(svd(*v), "cta-vic", None);
                }
            }
            3 => match (at(p, 0), at(p, 1), at(p, 2)) {
                (0x03, 0x0C, 0x00) => self.hdmi_block(p),
                (0xD8, 0x5D, 0xC4) => self.max_tmds_mhz.1 = (at(p, 4) != 0).then(|| u32::from(at(p, 4)) * 5),
                (0x1A, 0x00, 0x00) => self.amd_vrr_hz = (p.len() >= 7).then(|| (at(p, 5), at(p, 6))),
                (a, b, c) => self.undecoded.push(format!("vendor block {c:02X}{b:02X}{a:02X}")),
            },
            7 => self.extended(p),
            1 | 4 => {} // audio and speakers: no modes
            t => self.undecoded.push(format!("CTA data block tag {t}")),
        }
    }

    /// Adds one extension block (tag 0x02).
    pub fn block(&mut self, b: &[u8]) {
        let dtd_at = usize::from(at(b, 2));
        self.revision = self.revision.max(at(b, 1));
        self.ycbcr = (at(b, 3) & 0x20 != 0, at(b, 3) & 0x10 != 0);
        let mut i = 4;
        while i < dtd_at.min(127) {
            let (tag, n) = (at(b, i) >> 5, usize::from(at(b, i) & 31));
            let Some(p) = b.get(i + 1..i + 1 + n) else { break };
            self.data_block(tag, p);
            i += 1 + n;
        }
        let mut i = dtd_at;
        while i >= 4 && i + 18 <= 127 {
            match b.get(i..i + 18).and_then(|d| detailed(d, "cta-detailed")) {
                Some(m) => self.modes.push(m),
                None => break,
            }
            i += 18;
        }
    }

    /// Applies the 4:2:0 capability map (over the video data block codes, in order; an empty map means all).
    pub fn finish(&mut self) {
        let Some(map) = self.map420.take() else { return };
        let also: Vec<u32> = self
            .svds
            .iter()
            .enumerate()
            .filter(|(i, _)| map.is_empty() || map.get(i / 8).is_some_and(|m| m >> (i % 8) & 1 != 0))
            .map(|(_, v)| *v)
            .collect();
        for m in self.modes.iter_mut().filter(|m| m.from == "cta-vic" && m.vic.is_some_and(|v| also.contains(&v))) {
            m.ycbcr420 = Some("also");
        }
    }
}
