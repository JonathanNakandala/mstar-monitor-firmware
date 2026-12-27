//! The receiver rows of an HDMI source (Dell UP2718Q receivers 0 and 1, KTC and GP27U receivers 2 and 3), from a signal state: the packet
//! windows (AVI, GCP, DRM, SPD, audio InfoFrame), the vendor specific InfoFrame received flag, the TMDS clock count, the 1/40 ratio flag, the width register, the
//! capture rows and the flag latches the packets arm. The addresses are the spec's (`hdmi_input_spec.json`) as
//! resolved by `emu-devices` (a test in `emu-cli` compares these rows with that crate's scenario plans).
//! With the reading of the event word (a level, `arm_rows`) and a computed capture h period these rows lock
//! the firmware on the Dell (a run with `attach: lock`); no value here is a measurement: every value is [I] or [U].

// Prose names of packets (InfoFrame, DisplayPort) are not code.
#![allow(clippy::doc_markdown)]

use crate::dp::{Row, Tag};
use crate::drm_rows::{drm_frame, hdmi_drm_rows};
use crate::error::{Result, err};
use crate::hdmi_pkt::{AviParams, audio_if, avi, gcp_window, vrr_spd};
use crate::signal::{AudioKind, Format, Hdr, SignalState, VrrKind};

/// Rows served and flag bits armed for one HDMI source.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct HdmiRows {
    /// Served bytes, in the order of the scenario plans.
    pub rows: Vec<Row>,
    /// `(latch byte, bits)` armed when the source appears: the event word and the packet-present flags.
    pub arms: Vec<(u32, u32)>,
}

/// The first RIU byte of each register for receiver 0 and 1 (spec 1.2.1 handles with the per receiver offsets applied).
struct Regs {
    cable: u32,
    phy: u32,
    phy_lock: u32,
    clk_count: u32,
    ratio40: u32,
    timing0: u32,
    avi: u32,
    gcp: u32,
    spd: u32,
    audio_if: u32,
    drm: u32,
    flags: u32,
    flags2: u32,
    event: u32,
    capture: u32,
}

/// The pending word of the receiver event collector, one for every receiver (handle `0x173994`).
const PENDING: u32 = 0xA02E_7328;

const RX0: Regs = Regs {
    cable: 0xA000_0904,
    phy: 0xA02E_2404,
    phy_lock: 0xA02E_20C4,
    clk_count: 0xA02E_04F0,
    ratio40: 0xA02E_06C0,
    timing0: 0xA02E_6194,
    avi: 0xA02E_6100,
    gcp: 0xA02E_6054,
    spd: 0xA02E_611C,
    audio_if: 0xA02E_6150,
    drm: 0xA02E_6380,
    flags: 0xA02E_6004,
    flags2: 0xA02E_6008,
    event: 0xA02E_04C8,
    capture: 0xA026_1400,
};

impl Regs {
    /// The block of receiver `rx` (0 to 3). Every receiver is receiver 0 moved by a constant per register family: the PHY
    /// banks by 0, 0x600, 0x1000 and 0x1600, everything else by 0x400 per receiver, the cable pins by 8.
    fn of(rx: u8) -> Option<Self> {
        let n = u32::from(rx);
        let phy = *[0, 0x600, 0x1000, 0x1600].get(usize::from(rx))?;
        let r = RX0;
        Some(Self {
            cable: r.cable + 8 * n,
            phy: r.phy + phy,
            phy_lock: r.phy_lock + phy,
            clk_count: r.clk_count + 0x400 * n,
            ratio40: r.ratio40 + 0x400 * n,
            timing0: r.timing0 + 0x400 * n,
            avi: r.avi + 0x400 * n,
            gcp: r.gcp + 0x400 * n,
            spd: r.spd + 0x400 * n,
            audio_if: r.audio_if + 0x400 * n,
            drm: r.drm + 0x400 * n,
            flags: r.flags + 0x400 * n,
            flags2: r.flags2 + 0x400 * n,
            event: r.event + 0x400 * n,
            capture: r.capture + 0x400 * n,
        })
    }
}

/// The RIU byte of window byte `i` of a packet window at `base`: the receiver spaces the window in pairs, four bytes apart.
#[must_use]
pub const fn window_byte(base: u32, i: u32) -> u32 {
    base + (i / 2) * 4 + i % 2
}

/// The address of the general control packet colour depth byte (`SB1`, `CD` nibble) of receiver `rx` (0 to 3) [C].
#[must_use]
pub fn gcp_depth_address(rx: u8) -> Option<u32> {
    Regs::of(rx).map(|r| window_byte(r.gcp, 1))
}

/// The TMDS character rate in kHz a signal needs (pixel clock x deep colour factor, halved for 4:2:0, 4:2:2 stays in its
/// 24 bit container) and whether the 1/40 clock ratio (scrambling) applies, above 340 MHz or when the source scrambles.
#[must_use]
pub fn tmds(signal: &SignalState) -> (u32, bool) {
    let mut khz = u64::from(signal.timing.pixel_clock_khz);
    if signal.format == Format::Ycbcr420 {
        khz /= 2;
    }
    if signal.format != Format::Ycbcr422 {
        khz = khz * u64::from(signal.depth) / 8;
    }
    let khz = u32::try_from(khz).unwrap_or(u32::MAX);
    (khz, khz > 340_000 || signal.scrambling)
}

/// The VIC of a `cta:<n>` timing, 0 for any other.
fn vic_of(signal: &SignalState) -> u8 {
    signal.timing.name.strip_prefix("cta:").and_then(|r| r.split(' ').next()).and_then(|n| n.parse().ok()).unwrap_or(0)
}

struct Out {
    rows: Vec<Row>,
}

impl Out {
    fn byte(&mut self, address: u32, value: u8, tag: Tag, what: &'static str) {
        self.rows.push(Row { address, value, tag, what });
    }

    fn half(&mut self, address: u32, value: u16, tag: Tag, what: &'static str) {
        self.byte(address, value as u8, tag, what);
        self.byte(address + 1, (value >> 8) as u8, tag, what);
    }

    fn window(&mut self, base: u32, bytes: &[u8], tag: Tag, what: &'static str) {
        for (i, b) in (0u32..).zip(bytes) {
            self.byte(window_byte(base, i), *b, tag, what);
        }
    }
}

/// The rows of `signal` on HDMI receiver `rx` (Dell UP2718Q: 0 and 1; KTC and GP27U: 3 and 2).
///
/// # Errors
/// A receiver above 3; interlaced timing (no capture rows are known); a character rate above the HDMI 2.0 limit
/// (600 MHz); an active width the capture window cannot count (not a multiple of the pixel factor).
pub fn hdmi_rows(signal: &SignalState, rx: u8) -> Result<HdmiRows> {
    let regs = Regs::of(rx).ok_or_else(|| err("$.port", format!("HDMI receiver {rx} does not exist (0 to 3)")))?;
    let timing = &signal.timing;
    let bad = |m: String| Err(err("$.signals", format!("{}: {m}", timing.name)));
    if timing.interlaced {
        return bad("interlaced: the capture rows of an interlaced source are not known".to_owned());
    }
    let (khz, ratio) = tmds(signal);
    if khz > 600_000 {
        return bad(format!("needs a {khz} kHz character rate, above the HDMI 2.0 limit of 600000 kHz"));
    }
    let pf = (if ratio { 2 } else { 1 }) * (if signal.format == Format::Ycbcr420 { 2 } else { 1 });
    if !timing.hactive.is_multiple_of(pf) || !timing.htotal.is_multiple_of(pf) {
        return bad(format!("active width and total must be multiples of the pixel factor {pf}"));
    }
    let mut out = Out { rows: Vec::new() };
    let mut arms = vec![(regs.event, 0x8888), (regs.flags, 0x08)];
    out.byte(regs.cable, 0, Tag::C, "cable pin: bit 0 clear is a cable");
    out.byte(regs.phy, 1, Tag::I, "phy status 171202");
    out.byte(regs.phy_lock, 0x40, Tag::I, "phy lock");
    let clock = if ratio { khz / 4 } else { khz }; // above 340 MHz the TMDS clock is a quarter of the character rate
    let clk = u16::try_from(u64::from(clock) * 1584 / 148_500).unwrap_or(u16::MAX);
    out.half(regs.clk_count, clk, Tag::I, "TMDS clock count (1584 at 148.5 MHz)");
    out.byte(regs.ratio40, if ratio { 0x08 } else { 0 }, Tag::I, "clock ratio 1/40 flag");
    out.half(regs.timing0, timing.hactive as u16, Tag::I, "timing 0: active width");
    if signal.audio.kind != AudioKind::None {
        let lpcm = signal.audio.kind == AudioKind::Lpcm;
        let frame = audio_if(if lpcm { 1 } else { 2 }, 0);
        out.window(regs.audio_if, head(&frame.payload, 5), Tag::I, "audio InfoFrame PB1..PB5");
        arms.push((regs.flags, 0x02));
        if lpcm {
            arms.extend([(regs.flags, 0x20), (regs.flags, 0x40)]);
        }
    }
    let params =
        AviParams { format: signal.format, colorimetry: signal.colorimetry, range: signal.range, vic: vic_of(signal) };
    out.window(regs.avi, head(&avi(&params).payload, 5), Tag::I, "AVI InfoFrame PB1..PB5");
    if let Some(frame) = drm_frame(signal.hdr) {
        // The whole frame in the firmware's pair-swapped window order (EOTF at window byte 2, not 0).
        out.rows.extend(hdmi_drm_rows(regs.drm, &frame));
        arms.push((regs.flags2, 0x4000));
    }
    out.window(regs.gcp, &gcp_window(signal.depth, false), Tag::C, "general control packet SB0, SB1 (colour depth)");
    if signal.depth > 8 {
        arms.push((regs.flags, 0x10));
    }
    if signal.hdr == Hdr::DolbyVisionFlag {
        // Vendor specific InfoFrame (type 0x81): only its received flag. The application records it (port record `+0x2e`)
        // and never asks for the content [C code: `0x233757`; no caller of the packet reader passes 0x81], and the window
        // at `0xa02e60c0` is inside a refused span and not on the reviewed list, so it has no rows.
        arms.push((regs.flags, 0x80));
    }
    if signal.vrr.kind == VrrKind::Freesync {
        let hz = |v: f64| v.round().clamp(0.0, 255.0) as u8;
        let frame = vrr_spd(hz(signal.vrr.min_hz), hz(signal.vrr.max_hz), false, false);
        let count = if signal.vrr.max_hz > 0.0 { 8 } else { 6 };
        out.window(regs.spd, head(&frame.payload, count), Tag::U, "SPD InfoFrame, variable refresh layout");
        arms.push((regs.flags, 0x04));
    }
    capture(&mut out, regs.capture, signal, pf);
    Ok(HdmiRows { rows: out.rows, arms })
}

/// The latch arms of [`HdmiRows`] as constant rows: each `(address, bits)` is OR-ed per address and written little
/// endian over as many bytes as it has set. A run serves a latch byte as a level: the firmware's acknowledge writes are
/// ignored, the reading of the event word `0x170264` (it is the only reading under which the firmware locks).
#[must_use]
pub fn arm_rows(arms: &[(u32, u32)]) -> Vec<Row> {
    let mut words: std::collections::BTreeMap<u32, u32> = std::collections::BTreeMap::new();
    for (address, bits) in arms {
        *words.entry(*address).or_default() |= bits;
    }
    let mut rows = Vec::new();
    for (address, bits) in words {
        for (i, byte) in (0u32..).zip(bits.to_le_bytes()) {
            if byte != 0 {
                let what = "latch bits armed by the source, served as a level";
                rows.push(Row { address: address + i, value: byte, tag: Tag::I, what });
            }
        }
    }
    rows
}

/// [`arm_rows`] plus a zero row for every packet status byte of receiver `rx` that nothing arms: the flag bytes 0 and 1
/// (packet types, bits 0..15) and the high byte of the second word (HDR bit 14). The status bits are write-one-to-clear:
/// the firmware reads them and writes `0xffff` and `0xc000` back [C: `0x217026`]. The emulator latch keeps what was
/// written, so a byte with no row would read every one of those packets as received from then on. The bit meanings are
/// [I]: driver code for another `MStar` chip has flags for the same packet types that the firmware tests.
#[must_use]
pub fn latch_rows(rx: u8, arms: &[(u32, u32)]) -> Vec<Row> {
    let mut rows = arm_rows(arms);
    let Some(regs) = Regs::of(rx) else { return rows };
    // Receivers 2 and 3 (KTC, GP27U): that firmware writes 0xAF to the shared pending word once and would read it back
    // from the latch as receiver events [C run], taking paths that read registers no table holds. Served as 0 [I].
    let pending: &[u32] = if rx >= 2 { &[PENDING, PENDING + 1] } else { &[] };
    for address in [regs.flags, regs.flags + 1, regs.flags2 + 1].into_iter().chain(pending.iter().copied()) {
        if !rows.iter().any(|r| r.address == address) {
            rows.push(Row { address, value: 0, tag: Tag::I, what: "packet status byte with no packet of this source" });
        }
    }
    rows
}

/// The capture h period register: bit 15 set (1/8 units), the line period counted in 1/8 of a 12 MHz reference clock.
/// The firmware's Display Info refresh readout (`0x25c6e4`, every input kind) is `12 MHz / ((v + 4) >> 3) / v total`: it
/// forms the line rate as `120000 / count` in 100 Hz units from the count `capture_h_period` (`0x221bf3`) returns [C]. That
/// the capture engine of a real monitor counts this is [I] (nothing measured).
#[must_use]
pub fn h_period(htotal: u32, pixel_clock_khz: u32) -> u16 {
    let units =
        (96_000_000u64 * u64::from(htotal) + u64::from(pixel_clock_khz) * 500) / (u64::from(pixel_clock_khz) * 1000);
    0x8000 | u16::try_from(units.clamp(80, 0x3ffe)).unwrap_or(0x3ffe)
}

/// The first `n` bytes of `bytes` (all of them when shorter).
fn head(bytes: &[u8], n: usize) -> &[u8] {
    bytes.get(..n).unwrap_or(bytes)
}

/// The capture rows: the shape of the DisplayPort row moved to the port's capture base (spec 1.1.0, capture engine).
fn capture(o: &mut Out, base: u32, s: &SignalState, pf: u32) {
    let t = &s.timing;
    o.byte(base + 0x40, 0x02, Tag::I, "capture engine status");
    o.byte(base + 0x79, 0x00, Tag::I, "capture status bits");
    o.half(base + 0x7C, t.vtotal as u16, Tag::I, "capture v total");
    o.half(base + 0x48, 0, Tag::I, "capture v start");
    o.half(base + 0x4C, 0, Tag::I, "capture h start");
    o.half(base + 0x50, (t.vactive - 1) as u16, Tag::I, "capture v end");
    o.half(base + 0x54, (t.hactive / pf - 1) as u16, Tag::I, "capture h end (width / pixel factor - 1)");
    o.half(
        base + 0x80,
        h_period(t.htotal, t.pixel_clock_khz),
        Tag::I,
        "capture h period (12 MHz count in 1/8 units, bit 15)",
    );
    o.half(base + 0xA0, (t.htotal / pf - 1) as u16, Tag::I, "capture h total (htotal / pixel factor - 1)");
}
