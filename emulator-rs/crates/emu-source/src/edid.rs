//! A synthetic EDID builder: an EDID 1.4 base block and an optional CTA-861 extension, built from the public standards
//! with computed checksums. Nothing here is copied from a monitor: the manufacturer id is the made-up "SYN", the serial
//! is 0, the name is "SYNTHETIC". Presets are synthetic only.

use crate::error::{Result, err};
use crate::timing::Timing;
use crate::timing_table::{cta, dmt};

/// What to build.
#[derive(Clone, Debug, PartialEq)]
pub struct EdidSpec {
    /// Timings, the first is the preferred (detailed) one; CTA ones also go into the CTA video data block.
    pub timings: Vec<Timing>,
    /// Physical size in cm (width, height).
    pub size_cm: (u8, u8),
    /// Bits per component the base block declares (6, 8, 10, 12, 14 or 16).
    pub depth: u8,
    /// Add the HDR static metadata block (SDR, PQ and HLG EOTFs) and a colorimetry block.
    pub hdr: bool,
    /// The sink takes YCbCr 4:4:4 and 4:2:2 (CTA flags).
    pub ycbcr: bool,
    /// Add the HDMI vendor block (physical address 1.0.0.0).
    pub hdmi: bool,
}

const NAME: &[u8] = b"SYNTHETIC";

fn sum_fix(block: &mut [u8; 128]) {
    let s = block.iter().take(127).fold(0u8, |a, b| a.wrapping_add(*b));
    if let Some(last) = block.last_mut() {
        *last = 0u8.wrapping_sub(s);
    }
}

fn put(block: &mut [u8; 128], at: usize, bytes: &[u8]) {
    for (i, b) in bytes.iter().enumerate() {
        if let Some(slot) = block.get_mut(at + i) {
            *slot = *b;
        }
    }
}

/// The 18 byte detailed timing descriptor.
fn dtd(t: &Timing, size_cm: (u8, u8)) -> Result<[u8; 18]> {
    let (hb, vb) = (t.htotal - t.hactive, t.vtotal - t.vactive);
    let clock = t.pixel_clock_khz / 10;
    if clock > 0xffff
        || t.hactive > 4095
        || hb > 4095
        || t.vactive > 4095
        || vb > 4095
        || t.hfront > 1023
        || t.hsync > 1023
        || t.vfront > 63
        || t.vsync > 63
    {
        return Err(err("$.edid", format!("{} does not fit a detailed timing descriptor", t.name)));
    }
    let (wmm, hmm) = (u32::from(size_cm.0) * 10, u32::from(size_cm.1) * 10);
    let flags = 0x18 | u8::from(t.vsync_positive) << 2 | u8::from(t.hsync_positive) << 1 | u8::from(t.interlaced) << 7;
    Ok([
        clock as u8,
        (clock >> 8) as u8,
        t.hactive as u8,
        hb as u8,
        ((t.hactive >> 8) << 4 | hb >> 8) as u8,
        t.vactive as u8,
        vb as u8,
        ((t.vactive >> 8) << 4 | vb >> 8) as u8,
        t.hfront as u8,
        t.hsync as u8,
        ((t.vfront & 15) << 4 | (t.vsync & 15)) as u8,
        ((t.hfront >> 8) << 6 | (t.hsync >> 8) << 4 | (t.vfront >> 4) << 2 | (t.vsync >> 4)) as u8,
        wmm as u8,
        hmm as u8,
        ((wmm >> 8) << 4 | hmm >> 8) as u8,
        0,
        0,
        flags,
    ])
}

/// sRGB primaries and D65 white as the 10-bit chromaticity codes of bytes 25 to 34.
fn chromaticity() -> [u8; 10] {
    let c = |v: f64| (v * 1024.0).round() as u16;
    let [rx, ry, gx, gy, bx, by, wx, wy] = [0.640, 0.330, 0.300, 0.600, 0.150, 0.060, 0.3127, 0.3290].map(c);
    let low = |a: u16, b: u16, c: u16, d: u16| ((a & 3) << 6 | (b & 3) << 4 | (c & 3) << 2 | (d & 3)) as u8;
    [
        low(rx, ry, gx, gy),
        low(bx, by, wx, wy),
        (rx >> 2) as u8,
        (ry >> 2) as u8,
        (gx >> 2) as u8,
        (gy >> 2) as u8,
        (bx >> 2) as u8,
        (by >> 2) as u8,
        (wx >> 2) as u8,
        (wy >> 2) as u8,
    ]
}

/// The monitor range limits descriptor (tag 0xFD): refresh and line rates and the largest pixel clock of the timings.
fn range_limits(spec: &EdidSpec) -> [u8; 18] {
    let hz: Vec<f64> = spec.timings.iter().map(Timing::refresh_hz).collect();
    let khz: Vec<f64> = spec.timings.iter().map(|t| f64::from(t.pixel_clock_khz) / f64::from(t.htotal)).collect();
    let max_clock = spec.timings.iter().map(|t| t.pixel_clock_khz).max().unwrap_or(0);
    let low = |v: &[f64]| v.iter().copied().fold(f64::MAX, f64::min).floor().clamp(1.0, 255.0) as u8;
    let high = |v: &[f64]| v.iter().copied().fold(0.0, f64::max).ceil().clamp(1.0, 255.0) as u8;
    let clock = max_clock.div_ceil(10_000).min(255) as u8;
    [0, 0, 0, 0xFD, 0, low(&hz), high(&hz), low(&khz), high(&khz), clock, 0, 0x0a, 0x20, 0x20, 0x20, 0x20, 0x20, 0x20]
}

fn base(spec: &EdidSpec, extension: bool) -> Result<[u8; 128]> {
    let first = spec.timings.first().ok_or_else(|| err("$.edid", "at least one timing"))?;
    let mut blk = [0u8; 128];
    put(&mut blk, 0, &[0, 255, 255, 255, 255, 255, 255, 0]);
    let (s_code, y_code, n_code) = (19u16, 25u16, 14u16); // "SYN", 5 bits a letter
    put(&mut blk, 8, &((s_code << 10 | y_code << 5 | n_code).to_be_bytes()));
    put(&mut blk, 10, &[1, 0]);
    put(&mut blk, 16, &[0, 35, 1, 4]);
    let depth_bits = match spec.depth {
        6 => 1,
        8 => 2,
        10 => 3,
        12 => 4,
        14 => 5,
        16 => 6,
        d => return Err(err("$.edid.depth", format!("{d} is not an EDID depth"))),
    };
    let video = [0x80 | depth_bits << 4 | 5, spec.size_cm.0, spec.size_cm.1, 120, 0x06 | u8::from(spec.ycbcr) << 3];
    put(&mut blk, 20, &video);
    put(&mut blk, 25, &chromaticity());
    for i in 0..8 {
        put(&mut blk, 38 + 2 * i, &[1, 1]);
    }
    put(&mut blk, 54, &dtd(first, spec.size_cm)?);
    let mut name = [0x20u8; 13];
    name.iter_mut().zip(NAME.iter().chain(std::iter::once(&0x0a))).for_each(|(d, c)| *d = *c);
    put(&mut blk, 72, &[0, 0, 0, 0xFC, 0]);
    put(&mut blk, 77, &name);
    put(&mut blk, 90, &range_limits(spec));
    put(&mut blk, 108, &[0, 0, 0, 0x10, 0]);
    if let Some(count) = blk.get_mut(126) {
        *count = u8::from(extension);
    }
    sum_fix(&mut blk);
    Ok(blk)
}

fn cta_block(spec: &EdidSpec) -> [u8; 128] {
    let mut b = [0u8; 128];
    b[0] = 0x02;
    b[1] = 3;
    b[3] = u8::from(spec.ycbcr) * 0x30;
    let mut at = 4;
    let vics: Vec<u8> = spec
        .timings
        .iter()
        .filter_map(|t| t.name.strip_prefix("cta:")?.split(' ').next()?.parse::<u8>().ok())
        .take(30)
        .collect();
    let mut blocks: Vec<Vec<u8>> = Vec::new();
    if !vics.is_empty() {
        blocks.push([vec![2 << 5 | vics.len() as u8], vics].concat());
    }
    if spec.hdmi {
        blocks.push(vec![3 << 5 | 5, 0x03, 0x0C, 0x00, 0x10, 0x00]);
    }
    if spec.hdr {
        blocks.push(vec![7 << 5 | 3, 0x06, 0x0D, 0x01]); // SDR, PQ, HLG; static metadata type 1
        blocks.push(vec![7 << 5 | 2, 0x05, 0xE0]); // colorimetry: BT.2020 cYCC, YCC, RGB
    }
    for blk in &blocks {
        put(&mut b, at, blk);
        at += blk.len();
    }
    b[2] = at as u8;
    sum_fix(&mut b);
    b
}

/// Builds the EDID bytes: 128 for the base block, 256 with the CTA extension (added when the spec has CTA timings, HDR,
/// HDMI or YCbCr). Checksums are computed.
///
/// # Errors
/// No timing, a depth the EDID cannot declare, or a first timing that does not fit a detailed timing descriptor.
pub fn build_edid(spec: &EdidSpec) -> Result<Vec<u8>> {
    let ext = spec.hdr || spec.hdmi || spec.ycbcr || spec.timings.iter().skip(1).any(|t| t.name.starts_with("cta:"));
    let mut out = base(spec, ext)?.to_vec();
    if ext {
        out.extend_from_slice(&cta_block(spec));
    }
    Ok(out)
}

/// True if every 128 byte block of `edid` sums to 0 mod 256 and the length is a whole number of blocks.
#[must_use]
pub fn block_checksum_ok(edid: &[u8]) -> bool {
    !edid.is_empty()
        && edid.len().is_multiple_of(128)
        && edid.chunks(128).all(|c| c.iter().fold(0u8, |a, b| a.wrapping_add(*b)) == 0)
}

/// One line: block count, header, version and per-block checksum results. No names or serial are printed.
#[must_use]
pub fn summarize(edid: &[u8]) -> String {
    let header = edid.get(..8) == Some(&[0, 255, 255, 255, 255, 255, 255, 0]);
    let version = match edid.get(18..20) {
        Some([major, minor]) => format!("{major}.{minor}"),
        _ => "?".to_owned(),
    };
    let sums: Vec<&str> =
        edid.chunks(128).map(|c| if c.len() == 128 && block_checksum_ok(c) { "ok" } else { "bad" }).collect();
    format!(
        "{} bytes, {} blocks, header {}, version {version}, checksums [{}]",
        edid.len(),
        sums.len(),
        if header { "ok" } else { "bad" },
        sums.join(", ")
    )
}

/// The synthetic presets: name and spec.
fn presets() -> Vec<(&'static str, EdidSpec)> {
    let t = |c: &[u32], d: &[u32]| -> Vec<Timing> {
        c.iter().filter_map(|n| cta(*n)).chain(d.iter().filter_map(|n| dmt(*n))).collect()
    };
    vec![
        (
            "synthetic_fhd",
            EdidSpec {
                timings: t(&[16, 4], &[0x04]),
                size_cm: (52, 29),
                depth: 8,
                hdr: false,
                ycbcr: false,
                hdmi: false,
            },
        ),
        (
            "synthetic_uhd60",
            EdidSpec {
                timings: t(&[97, 16, 4], &[]),
                size_cm: (60, 34),
                depth: 8,
                hdr: false,
                ycbcr: true,
                hdmi: true,
            },
        ),
        (
            "synthetic_uhd60_hdr",
            EdidSpec {
                timings: t(&[97, 95, 16], &[]),
                size_cm: (60, 34),
                depth: 10,
                hdr: true,
                ycbcr: true,
                hdmi: true,
            },
        ),
    ]
}

/// The preset names.
#[must_use]
pub fn preset_names() -> Vec<&'static str> {
    presets().into_iter().map(|p| p.0).collect()
}

/// A preset by name.
#[must_use]
pub fn preset(name: &str) -> Option<EdidSpec> {
    presets().into_iter().find(|p| p.0 == name).map(|p| p.1)
}
