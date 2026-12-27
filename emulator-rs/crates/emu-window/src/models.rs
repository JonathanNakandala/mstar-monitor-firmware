//! The opt-in models a window can run with: saved-settings profile, 2D engine picture, delay timer, watchdog,
//! interrupt controller and tick delivery, data-cache checker, trust report. With none chosen nothing is attached and the
//! load is the one it was. The models themselves are those of `emu_machine`; this only says which and when: all but the
//! trust report are attached at power-on, so such a load is a real boot, never one from the snapshot cache.

use emu_machine::{Board, DcacheConfig, Delivery, EngineView, Machine, Settings, TrustConfig, attach_settings};
use std::path::{Path, PathBuf};

/// Which models to run with.
#[allow(clippy::struct_excessive_bools)] // one per command line switch
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Models {
    /// A saved-settings profile (`emu.settings/1`, Dell UP2718Q only).
    pub settings: Option<PathBuf>,
    /// Model the 2D engine and the OSD layers, for the second picture.
    pub gfx: bool,
    /// Model the delay timer on virtual time.
    pub timer: bool,
    /// Model the watchdog (implies the timer).
    pub watchdog: bool,
    /// Model the interrupt controller.
    pub irq: bool,
    /// Override the profile's tick delivery.
    pub delivery: Option<Delivery>,
    /// Check for missing data-cache flushes and invalidates.
    pub dcache: bool,
    /// Also model the 2D engine for the checker.
    pub dcache_ge: bool,
    /// Trust report ranges `LO:HI`.
    pub trust: Vec<String>,
}

/// The command line words [`Models::arg`] takes, for a usage text.
pub const USAGE: &str = "--settings FILE (Dell saved-settings profile), --gfx-view (2D engine and layers picture, key E), \
--timer-model, --watchdog, --irq-controller, --interrupt-delivery nested|vector, --dcache, --dcache-ge, --trust LO:HI \
(repeatable); key I shows what they found";

impl Models {
    /// Takes one command line word (with the value `next` gives it); false if it is not one of these.
    ///
    /// # Errors
    /// A missing or unknown value.
    pub fn arg(&mut self, word: &str, next: &mut dyn FnMut() -> Option<String>) -> Result<bool, String> {
        let mut value = || next().ok_or_else(|| format!("{word} needs a value"));
        match word {
            "--settings" => self.settings = Some(value()?.into()),
            "--gfx-view" => self.gfx = true,
            "--timer-model" => self.timer = true,
            "--watchdog" => self.watchdog = true,
            "--irq-controller" => self.irq = true,
            "--interrupt-delivery" => {
                self.delivery = Some(match value()?.as_str() {
                    "nested" => Delivery::Nested,
                    "vector" => Delivery::Vector,
                    other => return Err(format!("--interrupt-delivery: nested or vector, not {other:?}")),
                });
            }
            "--dcache" => self.dcache = true,
            "--dcache-ge" => (self.dcache, self.dcache_ge) = (true, true),
            "--trust" => self.trust.push(value()?),
            _ => return Ok(false),
        }
        Ok(true)
    }

    /// Whether something must be there from power-on (so the snapshot cache cannot serve the load).
    #[must_use]
    pub fn needs_power_on(&self) -> bool {
        self.settings.is_some()
            || self.gfx
            || self.timer
            || self.watchdog
            || self.irq
            || self.delivery.is_some()
            || self.dcache
    }

    /// The board with the delivery override.
    #[must_use]
    pub fn board(&self, mut board: Board) -> Board {
        if let Some(d) = self.delivery {
            board.interrupt.delivery = d;
        }
        board
    }

    /// Attaches the power-on models to a machine of `flash` that has not run yet.
    ///
    /// # Errors
    /// What a model refuses (a profile of another board, a bad file).
    pub fn attach(&self, flash: &[u8], m: &mut Machine) -> Result<Option<EngineView>, String> {
        let text = |e: emu_core::EmuError| e.to_string();
        if self.timer || self.watchdog {
            m.attach_timer().map_err(text)?;
        }
        if self.watchdog {
            m.attach_watchdog().map_err(text)?;
        }
        if self.irq {
            m.enable_irq_controller();
        }
        if let Some(path) = &self.settings {
            let settings = read_settings(path)?;
            let seed = Machine::from_board(flash, m.board().clone()).map_err(text)?;
            attach_settings(m, seed, &settings).map_err(|e| format!("{}: {e}", path.display()))?;
        }
        let view = if self.gfx { Some(m.attach_engine_view().map_err(text)?) } else { None };
        if self.dcache {
            if self.dcache_ge && view.is_none() {
                m.attach_ge();
            }
            m.start_dcache(DcacheConfig::default());
        }
        Ok(view)
    }

    /// Starts what begins after the boot (the trust report).
    ///
    /// # Errors
    /// Bad ranges.
    pub fn start(&self, m: &mut Machine) -> Result<(), String> {
        if self.trust.is_empty() {
            return Ok(());
        }
        let config = TrustConfig::parse(&self.trust).map_err(|e| e.to_string())?;
        m.start_trust(config).map_err(|e| e.to_string())
    }
}

/// Reads and checks a profile file.
///
/// # Errors
/// The file cannot be read or is not a profile.
pub fn read_settings(path: &Path) -> Result<Settings, String> {
    let named = |e: String| format!("{}: {e}", path.display());
    let text = std::fs::read_to_string(path).map_err(|e| named(e.to_string()))?;
    Settings::parse(&text).map_err(|e| named(e.to_string()))
}

/// The `*.json` files of a folder that are profiles, sorted.
#[must_use]
pub fn profiles_in(dir: &Path) -> Vec<PathBuf> {
    let Ok(read) = std::fs::read_dir(dir) else { return Vec::new() };
    let mut out: Vec<PathBuf> = read.filter_map(Result::ok).map(|e| e.path()).collect();
    out.retain(|p| p.extension().is_some_and(|x| x == "json") && read_settings(p).is_ok());
    out.sort();
    out
}

/// The profiles shipped with the emulator (`data/settings`), found above `cwd`.
#[must_use]
pub fn default_profiles(cwd: &Path) -> Vec<PathBuf> {
    cwd.ancestors()
        .flat_map(|d| [d.join("emulator-rs/data/settings"), d.join("data/settings")])
        .find(|d| d.is_dir())
        .map(|d| profiles_in(&d))
        .unwrap_or_default()
}
