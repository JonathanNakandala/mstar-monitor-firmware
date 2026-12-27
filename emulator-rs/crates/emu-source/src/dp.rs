//! Lowering a signal state to the `DisplayPort` receiver rows of the Dell UP2718Q port 1 (rx 1).
//!
//! The rows are the 22 byte rows of `emu-devices` `inputsignal.rs` (`displayport_4k60`) computed from the timing instead
//! of fixed: same addresses, same order, and for the 4K60 timing the same values (a golden test in `emu-cli` compares
//! them). Each value is the smallest one that makes the firmware's own checks pass [I]; the capture status is [U]
//! (measurement M1). The pixel clock relation is the firmware's (`0x2157bf`, `0x216800`, `0x2132be`) [C]. The capture
//! h period is the line period [`h_period`] counts, the same register and unit as on an HDMI port: the Display Info page
//! (`0x25c6e4`) takes the refresh from it and the capture v total, not from the MSA [C].

use crate::error::{Result, err};
use crate::hdmi::h_period;
use crate::signal::{Format, SignalState};
use crate::timing::Timing;

/// Evidence tag of a row.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Tag {
    /// Confirmed in the code or by a run.
    C,
    /// Inferred.
    I,
    /// Unknown (the smallest value that satisfies the firmware).
    U,
}

/// One served byte: RIU address, value, tag, meaning.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Row {
    /// RIU byte address.
    pub address: u32,
    /// Value read back.
    pub value: u8,
    /// Evidence tag.
    pub tag: Tag,
    /// What it is.
    pub what: &'static str,
}

/// `DisplayPort` link rate.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DpRate {
    /// 1.62 Gbit/s per lane.
    Rbr,
    /// 2.7 Gbit/s.
    Hbr,
    /// 5.4 Gbit/s.
    Hbr2,
    /// 8.1 Gbit/s.
    Hbr3,
}

impl DpRate {
    /// Parses `rbr`, `hbr`, `hbr2`, `hbr3`.
    #[must_use]
    pub fn parse(word: &str) -> Option<Self> {
        Some(match word {
            "rbr" => Self::Rbr,
            "hbr" => Self::Hbr,
            "hbr2" => Self::Hbr2,
            "hbr3" => Self::Hbr3,
            _ => return None,
        })
    }

    /// The DPCD-style link rate code (x 0.27 Gbit/s): 0x06, 0x0a, 0x14, 0x1e (HBR3 [I]).
    #[must_use]
    pub const fn code(self) -> u8 {
        match self {
            Self::Rbr => 0x06,
            Self::Hbr => 0x0a,
            Self::Hbr2 => 0x14,
            Self::Hbr3 => 0x1e,
        }
    }
}

/// A `DisplayPort` link: rate and lane count.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DpLink {
    /// Rate per lane.
    pub rate: DpRate,
    /// Lanes: 1, 2 or 4.
    pub lanes: u8,
}

/// The pixel clock the firmware derives, in 10 kHz units: `27 x rate_code x 100 x Mvid / Nvid` [C, `0x2157bf`].
#[must_use]
pub fn firmware_pixel_clock_10khz(rate_code: u8, mvid: u32, nvid: u32) -> u64 {
    27 * u64::from(rate_code) * 100 * u64::from(mvid) / u64::from(nvid.max(1))
}

/// The refresh the firmware derives, in Hz, with its integer steps: line rate `pixclk x 100 / htotal`, then
/// `line x 1000 / vtotal`, in units of 0.1 Hz [C, `0x216800`].
#[must_use]
#[allow(clippy::cast_precision_loss)] // tenths of Hz are far below 2^52
pub fn firmware_refresh_hz(pixel_clock_10khz: u64, htotal: u32, vtotal: u32) -> f64 {
    let line = pixel_clock_10khz * 100 / u64::from(htotal.max(1));
    (line * 1000 / u64::from(vtotal.max(1))) as f64 / 10.0
}

const NVID: u32 = 0x8000;

fn bits_per_pixel(s: &SignalState) -> f64 {
    let d = f64::from(s.depth);
    match s.format {
        Format::Rgb | Format::Ycbcr444 => 3.0 * d,
        Format::Ycbcr422 => 2.0 * d,
        Format::Ycbcr420 => 1.5 * d,
    }
}

/// The rows of a stable DP source on rx 1 with this signal over `link`.
///
/// # Errors
/// Interlaced timing (no capture rows are known), an active width not a multiple of 4, a vertical total outside
/// 201 to 0x1ffe (the firmware's fault range), a signal the link cannot carry (8b/10b payload), an Mvid outside 24 bits.
pub fn dp_rows(signal: &SignalState, link: &DpLink) -> Result<Vec<Row>> {
    let t = &signal.timing;
    let bad = |m: String| Err(err("$.signals", format!("{}: {m}", t.name)));
    if t.interlaced {
        return bad("interlaced: the capture rows of an interlaced source are not known".to_owned());
    }
    // a 4:2:0 source is captured at two pixels a count in each of the four units.
    let unit = if signal.format == Format::Ycbcr420 { 8 } else { 4 };
    if !t.hactive.is_multiple_of(unit) {
        return bad(format!("active width must be a multiple of {unit} (the capture engine's counting unit)"));
    }
    if !(201..=0x1ffe).contains(&t.vtotal) || t.htotal > 0xffff {
        return bad(format!("totals {}x{} are outside what the capture rows can hold", t.htotal, t.vtotal));
    }
    let need = f64::from(t.pixel_clock_khz) * 1000.0 * bits_per_pixel(signal);
    let have = f64::from(link.lanes) * f64::from(link.rate.code()) * 0.27e9 * 0.8;
    if need > have {
        return bad(format!(
            "needs {:.2} Gbit/s, the {} lane link carries {:.2} Gbit/s",
            need / 1e9,
            link.lanes,
            have / 1e9
        ));
    }
    let code = u32::from(link.rate.code());
    let mvid =
        (u64::from(t.pixel_clock_10khz()) * u64::from(NVID) + 27 * u64::from(code) * 50) / (27 * u64::from(code) * 100);
    let mvid = u32::try_from(mvid).ok().filter(|m| (1..1 << 24).contains(m));
    let Some(mvid) = mvid else {
        return bad("Mvid does not fit 24 bits".to_owned());
    };
    let lock: u16 = match link.lanes {
        4 => 0x7777,
        2 => 0x77,
        _ => 0x7,
    };
    let mut rows = Vec::with_capacity(22);
    byte(&mut rows, 0xA000_2588, 0x04, Tag::C, "rx1 DP video valid, bit 2");
    byte(&mut rows, 0xA02C_1A81, link.lanes, Tag::C, "rx1 lane count");
    half(&mut rows, 0xA02C_185C, lock, Tag::C, "rx1 lane lock nibbles");
    byte(&mut rows, 0xA02C_1A80, link.rate.code(), Tag::I, "rx1 link rate code");
    byte(&mut rows, 0xA02C_3CC0, mvid as u8, Tag::C, "rx1 MSA Mvid low");
    byte(&mut rows, 0xA02C_3CC1, (mvid >> 8) as u8, Tag::C, "rx1 MSA Mvid mid");
    byte(&mut rows, 0xA02C_3CC4, (mvid >> 16) as u8, Tag::C, "rx1 MSA Mvid high");
    byte(&mut rows, 0xA02C_3CC8, NVID as u8, Tag::C, "rx1 MSA Nvid low");
    byte(&mut rows, 0xA02C_3CC9, (NVID >> 8) as u8, Tag::C, "rx1 MSA Nvid mid");
    byte(&mut rows, 0xA02C_3CCC, (NVID >> 16) as u8, Tag::C, "rx1 MSA Nvid high");
    half(&mut rows, 0xA02C_3CD0, t.htotal as u16, Tag::C, "rx1 MSA htotal");
    half(&mut rows, 0xA02C_3CD4, t.vtotal as u16, Tag::C, "rx1 MSA vtotal");
    half(&mut rows, 0xA02C_3CD8, t.hactive as u16, Tag::I, "rx1 MSA active width");
    half(&mut rows, 0xA02C_3CDC, t.vactive as u16, Tag::I, "rx1 MSA active height");
    capture_rows(&mut rows, t, unit);
    if signal.format == Format::Ycbcr420 {
        rows.extend(crate::vsc_rows::dp_420_rows(signal.depth));
    } else {
        rows.extend(crate::vsc_rows::dp_msa_rows(signal));
    }
    if let Some(frame) = crate::drm_rows::drm_frame(signal.hdr) {
        rows.extend(crate::drm_rows::dp_drm_rows(1, &frame)); // the DRM packet page of rx 1
    }
    Ok(rows)
}

/// The capture engine of the port: status, line period, and the window it counts (`unit` pixels a count across).
fn capture_rows(rows: &mut Vec<Row>, t: &Timing, unit: u32) {
    byte(rows, 0xA026_0879, 0x00, Tag::I, "capture status bits 1:0 = 0");
    let period = h_period(t.htotal, t.pixel_clock_khz);
    half(rows, 0xA026_0880, period, Tag::I, "capture h period (12 MHz count in 1/8 units, bit 15)");
    half(rows, 0xA026_087C, t.vtotal as u16, Tag::C, "capture v total");
    half(rows, 0xA026_0848, 0, Tag::C, "capture v start");
    half(rows, 0xA026_084C, 0, Tag::C, "capture h start");
    half(rows, 0xA026_0850, (t.vactive - 1) as u16, Tag::C, "capture v end");
    half(rows, 0xA026_0854, (t.hactive / unit - 1) as u16, Tag::C, "capture h end (width / 4 - 1; / 8 for 4:2:0)");
    byte(rows, 0xA026_0840, 0x02, Tag::C, "capture engine status");
}

/// The capture byte base of the receiver [`dp_rows`] describes (receiver 1).
pub const DP_RX1_CAPTURE: u32 = 0xA026_0800;

/// [`dp_rows`] moved to receiver `rx` (0 or 1) and the capture bank at `capture`. The register blocks of the receivers
/// repeat at fixed strides: video valid and the MSA and packet pages `0x200` bytes a receiver, lane registers `0x1200`.
/// the KTC M27P20P and GP27U firmware poll receiver 0 (their `DisplayPort` connector) this way [C run].
///
/// # Errors
/// As [`dp_rows`], and a receiver other than 0 or 1 (no board has been shown to lock on one).
pub fn dp_rows_on(signal: &SignalState, link: &DpLink, rx: u32, capture: u32) -> Result<Vec<Row>> {
    if rx > 1 {
        return Err(err("$.port", format!("DP receiver {rx} has no rows (0 or 1)")));
    }
    let down = 1 - rx;
    let mut rows = dp_rows(signal, link)?;
    for row in &mut rows {
        let a = row.address;
        row.address = match a {
            0xA000_2588 | 0xA02C_3C00..=0xA02C_3DFF | 0xA02C_5000..=0xA02C_51FF => a - 0x200 * down,
            0xA02C_1800..=0xA02C_1BFF => a - 0x1200 * down,
            0xA026_0800..=0xA026_0BFF => a - DP_RX1_CAPTURE + capture,
            _ => a,
        };
    }
    Ok(rows)
}

fn byte(rows: &mut Vec<Row>, address: u32, value: u8, tag: Tag, what: &'static str) {
    rows.push(Row { address, value, tag, what });
}

/// A little-endian 16-bit register: low byte row, then high byte row.
fn half(rows: &mut Vec<Row>, address: u32, value: u16, tag: Tag, what: &'static str) {
    byte(rows, address, value as u8, tag, what);
    byte(rows, address + 1, (value >> 8) as u8, tag, what);
}
