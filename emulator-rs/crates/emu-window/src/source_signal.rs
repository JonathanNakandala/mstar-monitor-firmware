//! The vocabulary of the source menu: the signal presets, the verbs, and where a port's signal comes from.

use emu_source::{Colorimetry, Format, Hdr, SignalState, Timing};

/// Ticks a `hotplug` from the menu keeps the cable out.
pub const HOTPLUG_GAP: u64 = 2000;

/// The signal presets of the menu: id and label.
pub const PRESETS: [(&str, &str); 6] = [
    ("1080p60", "1080p60"),
    ("4k60", "4K60"),
    ("4k60-hdr10", "4K60 HDR10"),
    ("4k60-hlg", "4K60 HLG"),
    ("1080p60-ycbcr444", "1080p60 YCbCr444"),
    ("4k60-ycbcr420", "4K60 YCbCr420"),
];

/// The preset a plug without a choice uses (and the one the stock plug event is).
pub const DEFAULT_PRESET: &str = "4k60";

/// The signal of a preset.
#[must_use]
pub fn preset_signal(id: &str) -> Option<SignalState> {
    let vic = if id.starts_with("1080p") { "cta:16" } else { "cta:97" };
    let mut s = SignalState::new(Timing::named(vic, "$").ok()?);
    match id {
        "1080p60" | "4k60" => {}
        "4k60-hdr10" => (s.hdr, s.colorimetry) = (Hdr::Hdr10, Colorimetry::Bt2020),
        "4k60-hlg" => (s.hdr, s.colorimetry) = (Hdr::Hlg, Colorimetry::Bt2020),
        "1080p60-ycbcr444" => s.format = Format::Ycbcr444,
        "4k60-ycbcr420" => s.format = Format::Ycbcr420,
        _ => return None,
    }
    Some(s)
}

/// One verb of a port's menu.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Verb {
    /// Choose a preset: plugs an unplugged port, changes the signal of a plugged one.
    Preset(String),
    /// Plug the port's last signal (or give a blanked port its lock back).
    Plug,
    /// Pull the cable.
    Unplug,
    /// Signal lost, cable stays.
    Blank,
    /// Unplug and plug again after [`HOTPLUG_GAP`] ticks.
    Hotplug,
}

/// Where a port's signal comes from.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Signal {
    /// A menu preset.
    Preset(String),
    /// A named signal of the opened file.
    File(String),
}

impl Signal {
    pub(crate) fn label(&self) -> &str {
        match self {
            Self::Preset(id) => PRESETS.iter().find(|p| p.0 == id).map_or(id.as_str(), |p| p.1),
            Self::File(name) => name,
        }
    }
}
