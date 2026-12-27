//! Saved-settings profiles (`emu.settings/1`): a small file of named settings that becomes the content of the emulated
//! settings EEPROM, so a boot starts in a chosen state (`docs/settings_profiles.md`).
//!
//! The store is synthetic by construction: the image under test first boots on an **erased** emulated EEPROM, so the
//! firmware writes its own defaults; the named settings are then changed in that content and nothing else. No EEPROM
//! dump is read, and a profile cannot name an address or a byte. Dell UP2718Q only.
//!
//! Addresses are EEPROM offsets, which equal the offsets in the settings block at `*(0x3bfd70)` [C, loader
//! `0x262cb4`].

use crate::consts::BOOT_LIMIT;
use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};
use emu_devices::eeprom::I2cEeprom;
use serde_json::Value;

/// The schema word of a profile.
pub const SETTINGS_SCHEMA: &str = "emu.settings/1";
/// The one board the offsets are read from.
const BOARD: &str = "dell-up2718q";

/// First-run marker: the firmware writes it last on a first boot [C].
const MARKER_AT: usize = 0x0C00;
const MARKER: u8 = 0x27;
/// High byte of the flag word at `0xC3B`: bit 7 Smart HDR on, bit 4 Vivid.
const HDR_FLAGS_AT: usize = 0x0C3C;
const HDR_ON: u8 = 0x80;
const HDR_VIVID: u8 = 0x10;
/// Low byte of the flag word at `0xC3D`: the stored Uniformity choice of presets Standard (1), Custom (2), Color Temp (3).
const UNIFORMITY_AT: usize = 0x0C3D;
const UNIFORMITY_BITS: u8 = 0x0E;
/// Brightness slots, one byte per input: normal, `ComfortView`, Color Space 2.
const BRIGHTNESS_AT: [usize; 3] = [0x0C89, 0x0CE4, 0x0C99];
const INPUTS: usize = 4;
/// Low byte of the flag word at `0xC3B`: bits 1 and 2 are the factory-mode flag (DDC `C0 11 03` sets it, `C0 11 00`
/// clears it).
const FACTORY_AT: usize = 0x0C3B;
const FACTORY_BITS: u8 = 0x06;
/// PIP/PBP mode (0 off, 1 PIP, 2 PBP) and the input of window 0 (main) and window 1 (sub).
const LAYOUT_AT: usize = 0x0C56;
const MAIN_INPUT_AT: usize = 0x0C58;
const SUB_INPUT_AT: usize = 0x0C59;
/// Picture records: the Preset Mode byte of window `w` and input `i` is at `PRESET_AT + w * 0x23 + i * 0x8C`.
const PRESET_AT: usize = 0x1CF4;
const WINDOWS: usize = 4;
const WINDOW_STRIDE: usize = 0x23;
const INPUT_STRIDE: usize = 0x8C;

/// The `preset` names, in the order of the stored number.
pub const PRESETS: [&str; 7] = ["standard", "comfortview", "movie", "game", "color_temp", "color_space", "custom"];
/// The `smart_hdr` names.
pub const SMART_HDR: [&str; 3] = ["off", "normal", "vivid"];
/// The `layout` names, in the order of the stored number.
const LAYOUTS: [&str; 3] = ["off", "pip", "pbp"];
/// The `main_input` and `sub_input` names, in the order of the stored number (DDC `60` reads `0f`, `10`, `11`, `12`) [C run].
const INPUT_NAMES: [&str; 4] = ["dp", "mdp", "hdmi1", "hdmi2"];
/// The setting names.
pub const NAMES: [&str; 8] =
    ["smart_hdr", "preset", "brightness", "uniformity", "factory_mode", "layout", "main_input", "sub_input"];

/// A parsed profile. A setting left out keeps the firmware's own default.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Settings {
    /// Smart HDR: index into [`SMART_HDR`].
    pub smart_hdr: Option<u8>,
    /// Preset Mode of every input and window: index into [`PRESETS`].
    pub preset: Option<u8>,
    /// Brightness 0..=100 of every input.
    pub brightness: Option<u8>,
    /// The stored Uniformity Compensation choice.
    pub uniformity: Option<bool>,
    /// The factory-mode flag.
    pub factory_mode: Option<bool>,
    /// PIP/PBP mode: index into `LAYOUTS` order.
    pub layout: Option<u8>,
    /// Input of the main window: index into `INPUT_NAMES` order.
    pub main_input: Option<u8>,
    /// Input of the sub window: index into `INPUT_NAMES` order.
    pub sub_input: Option<u8>,
}

fn bad(why: impl Into<String>) -> EmuError {
    EmuError::InvalidArgument(format!("settings profile: {}", why.into()))
}

fn name_in(key: &str, v: &Value, names: &[&str]) -> EmuResult<u8> {
    v.as_str()
        .and_then(|s| names.iter().position(|n| *n == s))
        .and_then(|i| u8::try_from(i).ok())
        .ok_or_else(|| bad(format!("{key}: {v} is not one of {}", names.join(", "))))
}

fn flag_in(key: &str, v: &Value) -> EmuResult<bool> {
    v.as_bool().ok_or_else(|| bad(format!("{key}: true or false")))
}

impl Settings {
    /// Parses a profile document.
    ///
    /// # Errors
    /// Not JSON, another schema or board, an unknown field or setting, or a value out of range.
    pub fn parse(text: &str) -> EmuResult<Self> {
        Self::from_value(&serde_json::from_str(text).map_err(|e| bad(e.to_string()))?)
    }

    /// As [`Settings::parse`] for a document already read.
    ///
    /// # Errors
    /// As [`Settings::parse`].
    pub fn from_value(doc: &Value) -> EmuResult<Self> {
        let top = doc.as_object().ok_or_else(|| bad("the document is a JSON object"))?;
        if let Some(k) = top.keys().find(|k| !["schema", "board", "description", "settings"].contains(&k.as_str())) {
            return Err(bad(format!("unknown field {k:?}")));
        }
        for (key, want) in [("schema", SETTINGS_SCHEMA), ("board", BOARD)] {
            if top.get(key).and_then(Value::as_str) != Some(want) {
                return Err(bad(format!("{key} must be {want:?}")));
            }
        }
        let map = top.get("settings").and_then(Value::as_object).ok_or_else(|| bad("settings: an object"))?;
        let mut out = Self::default();
        for (key, v) in map {
            match key.as_str() {
                "smart_hdr" => out.smart_hdr = Some(name_in(key, v, &SMART_HDR)?),
                "preset" => out.preset = Some(name_in(key, v, &PRESETS)?),
                "brightness" => {
                    let n = v.as_u64().and_then(|n| u8::try_from(n).ok()).filter(|n| *n <= 100);
                    out.brightness = Some(n.ok_or_else(|| bad(format!("brightness: {v} is not 0 to 100")))?);
                }
                "uniformity" => out.uniformity = Some(flag_in(key, v)?),
                "factory_mode" => out.factory_mode = Some(flag_in(key, v)?),
                "layout" => out.layout = Some(name_in(key, v, &LAYOUTS)?),
                "main_input" => out.main_input = Some(name_in(key, v, &INPUT_NAMES)?),
                "sub_input" => out.sub_input = Some(name_in(key, v, &INPUT_NAMES)?),
                other => return Err(bad(format!("unknown setting {other:?} (known: {})", NAMES.join(", ")))),
            }
        }
        Ok(out)
    }

    /// The changes to a store: `(offset, bits cleared, bits set)`.
    #[must_use]
    pub fn edits(&self) -> Vec<(usize, u8, u8)> {
        let mut out = Vec::new();
        if let Some(mode) = self.smart_hdr {
            let (clear, set) = match mode {
                0 => (HDR_ON, 0),
                1 => (HDR_ON | HDR_VIVID, HDR_ON),
                _ => (HDR_ON | HDR_VIVID, HDR_ON | HDR_VIVID),
            };
            out.push((HDR_FLAGS_AT, clear, set));
        }
        if let Some(on) = self.uniformity {
            out.push((UNIFORMITY_AT, UNIFORMITY_BITS, if on { UNIFORMITY_BITS } else { 0 }));
        }
        if let Some(on) = self.factory_mode {
            out.push((FACTORY_AT, FACTORY_BITS, if on { FACTORY_BITS } else { 0 }));
        }
        for (at, value) in [(LAYOUT_AT, self.layout), (MAIN_INPUT_AT, self.main_input), (SUB_INPUT_AT, self.sub_input)]
        {
            out.extend(value.map(|v| (at, 0xFF, v)));
        }
        if let Some(v) = self.brightness {
            for base in BRIGHTNESS_AT {
                out.extend((0..INPUTS).map(|i| (base + i, 0xFF, v)));
            }
        }
        if let Some(p) = self.preset {
            for w in 0..WINDOWS {
                out.extend((0..INPUTS).map(|i| (PRESET_AT + w * WINDOW_STRIDE + i * INPUT_STRIDE, 0xFF, p)));
            }
        }
        out
    }

    /// Applies [`Settings::edits`] to a store the firmware has initialised.
    ///
    /// # Errors
    /// The store is too short, or does not carry the first-run marker (the firmware would overwrite it at boot).
    pub fn apply(&self, store: &mut [u8]) -> EmuResult<()> {
        if store.get(MARKER_AT) != Some(&MARKER) {
            return Err(bad("the firmware did not initialise the store (no marker at 0x0C00)"));
        }
        for (at, clear, set) in self.edits() {
            let byte = store.get_mut(at).ok_or_else(|| bad("the store is too short"))?;
            *byte = (*byte & !clear) | set;
        }
        Ok(())
    }
}

/// The store content for `settings`: boots `seed` (a fresh machine of the image under test, no EEPROM attached) to its
/// main loop on an erased EEPROM, takes what the firmware wrote and applies the settings.
///
/// # Errors
/// Another board, a boot that stops, or a store the firmware did not initialise.
pub fn settings_store(mut seed: Machine, settings: &Settings) -> EmuResult<Vec<u8>> {
    if !seed.board().id.starts_with(BOARD) {
        return Err(bad(format!("offsets are known for {BOARD} only, not {}", seed.board().id)));
    }
    seed.attach_eeprom(I2cEeprom::default());
    let at = seed.main_loop()?;
    seed.run_until(&[at], BOOT_LIMIT)?;
    let mut store = seed.eeprom_data().ok_or_else(|| bad("no EEPROM"))?;
    settings.apply(&mut store)?;
    Ok(store)
}

/// [`settings_store`] attached to `machine`: the next boot of `machine` loads it.
///
/// # Errors
/// As [`settings_store`].
pub fn attach_settings(machine: &mut Machine, seed: Machine, settings: &Settings) -> EmuResult<()> {
    let store = settings_store(seed, settings)?;
    machine.attach_eeprom(I2cEeprom::with_image(&store)?);
    Ok(())
}

#[cfg(test)]
#[path = "settings_tests.rs"]
mod tests;
