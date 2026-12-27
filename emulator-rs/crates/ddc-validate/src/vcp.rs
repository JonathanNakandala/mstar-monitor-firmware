//! VCP code table (MCCS 2.2a, the codes a monitor commonly has) with access flags and value kind.
//! Written from the public feature list, not copied text. Names are short labels.

/// Who may do what to a feature.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Access {
    /// Get only.
    ReadOnly,
    /// Set only (a Get must be answered "unsupported").
    WriteOnly,
    /// Both.
    ReadWrite,
}

/// Value kind.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// Continuous: current is within `0..=max`.
    Continuous,
    /// Non-continuous: a list of discrete values.
    NonContinuous,
    /// Table: read and written in fragments.
    Table,
}

/// One table row.
#[derive(Clone, Copy, Debug)]
pub struct Feature {
    /// VCP code.
    pub code: u8,
    /// Label.
    pub name: &'static str,
    /// Access.
    pub access: Access,
    /// Kind.
    pub kind: Kind,
}

use Access::{ReadOnly as R, ReadWrite as RW, WriteOnly as W};
use Kind::{Continuous as C, NonContinuous as NC, Table as T};

const fn f(code: u8, name: &'static str, access: Access, kind: Kind) -> Feature {
    Feature { code, name, access, kind }
}

/// The standard features.
pub const FEATURES: &[Feature] = &[
    f(0x01, "degauss", W, NC),
    f(0x02, "new control value", RW, NC),
    f(0x03, "soft controls", RW, NC),
    f(0x04, "restore factory defaults", W, NC),
    f(0x05, "restore brightness and contrast", W, NC),
    f(0x06, "restore geometry", W, NC),
    f(0x08, "restore colour defaults", W, NC),
    f(0x0A, "restore TV defaults", W, NC),
    f(0x0B, "colour temperature increment", R, NC),
    f(0x0C, "colour temperature request", RW, C),
    f(0x0E, "clock", RW, C),
    f(0x10, "luminance", RW, C),
    f(0x12, "contrast", RW, C),
    f(0x13, "backlight control", RW, C),
    f(0x14, "select colour preset", RW, NC),
    f(0x16, "video gain red", RW, C),
    f(0x18, "video gain green", RW, C),
    f(0x1A, "video gain blue", RW, C),
    f(0x1C, "focus", RW, C),
    f(0x1E, "auto setup", RW, NC),
    f(0x1F, "auto colour setup", RW, NC),
    f(0x20, "horizontal position", RW, C),
    f(0x22, "horizontal size", RW, C),
    f(0x30, "vertical position", RW, C),
    f(0x32, "vertical size", RW, C),
    f(0x3E, "clock phase", RW, C),
    f(0x52, "active control", R, NC),
    f(0x54, "colour temperature select", RW, NC),
    f(0x59, "six-axis saturation red", RW, C),
    f(0x5A, "six-axis saturation yellow", RW, C),
    f(0x5B, "six-axis saturation green", RW, C),
    f(0x5C, "six-axis saturation cyan", RW, C),
    f(0x5D, "six-axis saturation blue", RW, C),
    f(0x5E, "six-axis saturation magenta", RW, C),
    f(0x60, "input source", RW, NC),
    f(0x62, "audio speaker volume", RW, C),
    f(0x6C, "video black level red", RW, C),
    f(0x6E, "video black level green", RW, C),
    f(0x70, "video black level blue", RW, C),
    f(0x87, "sharpness", RW, C),
    f(0x8A, "colour saturation", RW, C),
    f(0x8D, "audio mute", RW, NC),
    f(0x90, "hue", RW, C),
    f(0x9B, "six-axis hue red", RW, C),
    f(0x9C, "six-axis hue yellow", RW, C),
    f(0x9D, "six-axis hue green", RW, C),
    f(0x9E, "six-axis hue cyan", RW, C),
    f(0x9F, "six-axis hue blue", RW, C),
    f(0xA0, "six-axis hue magenta", RW, C),
    f(0xA2, "auto setup on/off", W, NC),
    f(0xA5, "window select", RW, NC),
    f(0xAA, "screen orientation", R, NC),
    f(0xAC, "horizontal frequency", R, C),
    f(0xAE, "vertical frequency", R, C),
    f(0xB0, "settings store/restore", W, NC),
    f(0xB2, "flat panel sub-pixel layout", R, NC),
    f(0xB6, "display technology type", R, NC),
    f(0xC0, "display usage time", R, C),
    f(0xC2, "display descriptor length", R, C),
    f(0xC3, "transmit display descriptor", RW, T),
    f(0xC4, "enable display of descriptor", RW, NC),
    f(0xC6, "application enable key", R, NC),
    f(0xC8, "display controller type", R, NC),
    f(0xC9, "display firmware level", R, C),
    f(0xCA, "OSD / button control", RW, NC),
    f(0xCC, "OSD language", RW, NC),
    f(0xD6, "power mode", RW, NC),
    f(0xDC, "display application", RW, NC),
    f(0xDF, "VCP version", R, NC),
];

/// The row of a standard code.
#[must_use]
pub fn lookup(code: u8) -> Option<&'static Feature> {
    FEATURES.iter().find(|x| x.code == code)
}

/// Whether `code` lies in the manufacturer-specific range (0xE0..=0xFF).
#[must_use]
pub const fn is_manufacturer(code: u8) -> bool {
    code >= 0xE0
}

/// A short class text for a code: standard, manufacturer or unlisted.
#[must_use]
pub fn class(code: u8) -> &'static str {
    if lookup(code).is_some() {
        "standard"
    } else if is_manufacturer(code) {
        "manufacturer-specific"
    } else if code == 0 {
        "reserved"
    } else {
        "not in table (MCCS-defined elsewhere, reserved or non-standard)"
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn table_is_sorted_and_unique() {
        assert!(FEATURES.windows(2).all(|w| w[0].code < w[1].code));
    }

    #[test]
    fn lookups() {
        assert_eq!(lookup(0x10).unwrap().access, RW);
        assert_eq!(lookup(0x04).unwrap().access, W);
        assert_eq!(lookup(0xDF).unwrap().access, R);
        assert!(lookup(0xF0).is_none() && is_manufacturer(0xF0));
        assert_eq!(class(0), "reserved");
    }
}
