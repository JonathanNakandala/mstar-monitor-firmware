//! The 128 byte EDID base block (VESA E-EDID 1.3 and 1.4).

use crate::bytes::at;
use crate::mode::Mode;
use crate::tables::{ESTABLISHED, ESTABLISHED_III};

/// The 8 bytes every base block starts with.
pub const MAGIC: [u8; 8] = [0, 255, 255, 255, 255, 255, 255, 0];

/// What the monitor range limits descriptor says.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RangeLimits {
    /// Vertical Hz, minimum and maximum.
    pub v_hz: (u32, u32),
    /// Horizontal kHz, minimum and maximum.
    pub h_khz: (u32, u32),
    /// Maximum pixel clock in MHz.
    pub max_clock_mhz: u32,
}

/// The base block. The serial number is never read into a field.
#[derive(Clone, Debug, Default)]
pub struct Base {
    /// Three letter PNP id.
    pub manufacturer: String,
    /// Product code.
    pub product: u16,
    /// Week of manufacture byte.
    pub week: u8,
    /// Year.
    pub year: u32,
    /// `major.minor`.
    pub version: String,
    /// `dp`, `hdmi`, `analog` or nothing, from the input definition byte (EDID 1.4).
    pub interface: Option<&'static str>,
    /// Model name descriptor.
    pub name: Option<String>,
    /// `none`, `zero-or-placeholder` or `present`: the value itself is never kept.
    pub serial_kind: &'static str,
    /// Continuous frequency bit (byte 24 bit 0, EDID 1.4).
    pub continuous: bool,
    /// Extension count byte.
    pub extensions: u8,
    /// Range limits.
    pub range: Option<RangeLimits>,
    /// Modes of the established, standard and detailed timings.
    pub modes: Vec<Mode>,
    /// Descriptors this decoder does not expand.
    pub undecoded: Vec<String>,
}

fn standard(b0: u8, b1: u8, minor: u8) -> Option<Mode> {
    if b0 == 0 || (b0, b1) == (1, 1) {
        return None;
    }
    let w = (u32::from(b0) + 31) * 8;
    let (num, den) = match b1 >> 6 {
        0 if minor >= 3 => (10, 16),
        0 => (1, 1),
        1 => (3, 4),
        2 => (4, 5),
        _ => (9, 16),
    };
    Some(Mode::new(w, w * num / den, f64::from(b1 & 63) + 60.0, "standard"))
}

/// An 18 byte detailed timing descriptor; `None` when it is a display descriptor or empty.
#[must_use]
pub fn detailed(d: &[u8], from: &'static str) -> Option<Mode> {
    let clock = (u32::from(at(d, 0)) | u32::from(at(d, 1)) << 8) * 10;
    let n = |i| u32::from(at(d, i));
    let active = (n(2) | (n(4) >> 4) << 8, n(5) | (n(7) >> 4) << 8);
    let blank = (n(3) | (n(4) & 15) << 8, n(6) | (n(7) & 15) << 8);
    if clock == 0 || active.0 == 0 {
        return None;
    }
    let total = (active.0 + blank.0, active.1 + blank.1);
    Some(Mode::detailed(active, total, clock, at(d, 17) & 0x80 != 0, from))
}

fn text(d: &[u8]) -> String {
    let t = d.get(5..18).unwrap_or(&[]);
    let t = t.split(|c| *c == b'\n').next().unwrap_or(&[]);
    t.iter()
        .filter(|c| c.is_ascii_graphic() || **c == b' ')
        .map(|c| char::from(*c))
        .collect::<String>()
        .trim()
        .to_owned()
}

fn descriptor(d: &[u8], out: &mut Base, minor: u8) {
    if at(d, 0) != 0 || at(d, 1) != 0 {
        out.modes.extend(detailed(d, "detailed"));
        return;
    }
    match at(d, 3) {
        0xFC => out.name = Some(text(d)),
        0xFD => {
            let off = at(d, 4);
            let plus = |on: bool| if on { 255 } else { 0 };
            let v = |i| u32::from(at(d, i));
            out.range = Some(RangeLimits {
                v_hz: (v(5) + plus(off & 3 == 3), v(6) + plus(off & 2 != 0)),
                h_khz: (v(7) + plus(off >> 2 & 3 == 3), v(8) + plus(off >> 2 & 2 != 0)),
                max_clock_mhz: v(9) * 10,
            });
        }
        0xFA => out.modes.extend((0..6).filter_map(|j| standard(at(d, 5 + 2 * j), at(d, 6 + 2 * j), minor))),
        0xF7 => {
            for (i, (w, h, r)) in ESTABLISHED_III.iter().enumerate() {
                if at(d, 6 + i / 8) & (0x80 >> (i % 8)) != 0 {
                    out.modes.push(Mode::new(*w, *h, f64::from(*r), "established"));
                }
            }
        }
        0xFF | 0xFE | 0x10 => {}
        tag => out.undecoded.push(format!("base descriptor {tag:#04x}")),
    }
}

fn serial_kind(b: &[u8]) -> &'static str {
    let number = b.get(12..16).unwrap_or(&[]);
    let digits: Vec<u8> = [54, 72, 90, 108]
        .iter()
        .filter_map(|i| b.get(*i..*i + 18))
        .filter(|d| at(d, 0) == 0 && at(d, 1) == 0 && at(d, 3) == 0xFF)
        .flat_map(|d| d.iter().skip(5).take_while(|c| **c != b'\n').copied())
        .collect();
    let zero = number.iter().all(|c| *c == 0);
    if digits.is_empty() && zero {
        "none"
    } else if digits.iter().all(|c| *c == 0 || *c == b'0' || *c == b' ') && (zero || number == [1, 1, 1, 1]) {
        "zero-or-placeholder"
    } else {
        "present"
    }
}

/// Reads a base block (the first 128 bytes of `b`).
#[must_use]
pub fn decode(b: &[u8]) -> Base {
    let m = u16::from(at(b, 8)) << 8 | u16::from(at(b, 9));
    let letter = |s: u16| match (m >> s) & 31 {
        c @ 1..=26 => char::from(b'@' + c as u8),
        _ => '?',
    };
    let minor = at(b, 19);
    let input = at(b, 20);
    let interface = match (input & 0x80 != 0, minor >= 4, input & 15) {
        (false, ..) => Some("analog"),
        (true, true, 2 | 3) => Some("hdmi"),
        (true, true, 5) => Some("dp"),
        _ => None,
    };
    let mut out = Base {
        manufacturer: [letter(10), letter(5), letter(0)].iter().collect(),
        product: u16::from(at(b, 10)) | u16::from(at(b, 11)) << 8,
        week: at(b, 16),
        year: u32::from(at(b, 17)) + 1990,
        version: format!("{}.{minor}", at(b, 18)),
        interface,
        serial_kind: serial_kind(b),
        continuous: minor >= 4 && at(b, 24) & 1 != 0,
        extensions: at(b, 126),
        ..Base::default()
    };
    for (i, (w, h, r, interlaced)) in ESTABLISHED.iter().enumerate() {
        if at(b, 35 + i / 8) & (0x80 >> (i % 8)) != 0 {
            out.modes.push(Mode { interlaced: *interlaced, ..Mode::new(*w, *h, f64::from(*r), "established") });
        }
    }
    out.modes.extend((0..8).filter_map(|i| standard(at(b, 38 + 2 * i), at(b, 39 + 2 * i), minor)));
    for i in [54, 72, 90, 108] {
        if let Some(d) = b.get(i..i + 18) {
            descriptor(d, &mut out, minor);
        }
    }
    out
}
