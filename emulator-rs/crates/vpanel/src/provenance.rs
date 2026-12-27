//! What is real firmware, what is modelled and what is assumed: printed, drawn under every picture and exported.

use crate::firmware::{Mode, Panel};
use crate::picture::StatSource;
use crate::session::Config;

/// The first line: source and mode.
#[must_use]
pub fn title(source: &str, mode: Mode) -> String {
    let mode = match mode {
        Mode::Normal => "NORMAL",
        Mode::Vivid => "VIVID",
    };
    format!("VIRTUAL PANEL (NOT A MEASUREMENT)  SOURCE: {source}  SMART HDR {mode}")
}

/// The lines. Characters are limited to what the built-in font draws.
#[must_use]
pub fn lines(source: &str, config: &Config, panels: &[(&str, &Panel)]) -> Vec<String> {
    let o = &config.optics;
    let stat = match config.stat {
        StatSource::Max => "MAX(R G B)",
        StatSource::Luma => "BT709 LUMA",
    };
    let mut out = vec![
        title(source, config.mode),
        "REAL FIRMWARE (EMULATED): THE PER-VSYNC LOCAL DIMMING ROUTINE FROM ZONE".to_string(),
        "  STATISTICS TO THE LED DRIVER PACKET: BLEND, BLUR, FADE, CURVE, POWER LIMIT".to_string(),
    ];
    for (name, p) in panels {
        let s = p.settings;
        out.push(format!(
            "  {name}: STRENGTH {} BLEND {} LEVEL {:04X} RISE {} FALL {} (READ BACK)",
            s.strength, s.blend, s.level, s.rise, s.fall
        ));
    }
    out.extend(entry(config));
    out.extend([
        format!("MODELLED: ZONE AVERAGE/MAX (HARDWARE BLOCK, {stat}), LED SPREAD, LCD"),
        format!(
            "ASSUMED, NOT MEASURED: SPREAD {} ZONES, TAIL {}X{}, CONTRAST {:.0}:1,",
            o.sigma, o.tail_weight, o.tail_sigma, o.contrast
        ),
        format!(
            "  GAMMA {}, PEAK {:.0} NIT, AMBIENT {}, BACKLIGHT DELAY {}, 60 UPDATES/S,",
            o.gamma, o.peak, o.ambient, config.latency
        ),
        "  LED LIGHT LINEAR IN DRIVER BYTE. NO METER DATA MATCHES THIS MODEL YET".to_string(),
        "NOT INCLUDED: HDR PQ/TONE MAP, COLOUR PATH, OVERDRIVE, LCD RESPONSE TIME".to_string(),
        "  INPUT VALUES ARE TAKEN AS PANEL CODES".to_string(),
    ]);
    if config.patch.is_some() {
        out.push("PATCH: APPLIED IN EMULATOR RAM ONLY. NOTHING ON DISK OR MONITOR CHANGED".to_string());
    }
    out
}

/// How HDR is entered and the dimming is driven.
fn entry(config: &Config) -> Vec<String> {
    if config.closed.is_none() {
        return vec!["STOOD IN: HDR MODE ENTERED BY CALL (NO HDR SIGNAL), VSYNC BY CALL".to_string()];
    }
    let mut lines = vec![
        "CLOSED LOOP: THE FIRMWARE ENTERED HDR FROM A MODELLED HDR10 SOURCE; ITS MAIN".to_string(),
        "  LOOP RUNS; DIMMING IS ITS VSYNC INTERRUPT; THE DUTY IS READ OFF THE SPI WIRE".to_string(),
        "MODELLED TOO: THE SOURCE, THE VSYNC INTERRUPT TIMING, THE HISTOGRAM".to_string(),
    ];
    if config.mode == Mode::Normal {
        lines.push("NORMAL OUTPUT CURVE IS PER-UNIT EEPROM DATA: NONE HERE, SO IDENTITY".to_string());
    }
    lines
}
