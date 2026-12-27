//! The loop's commands: everything a key or a menu item can ask for, as one enum. The keyboard goes through
//! [`keymap`] and a menu item through [`crate::menu::command`], both into `App::run`, so a key and a menu item cannot drift apart.

use crate::input::Key;
use crate::source_panel::Verb;
use std::path::PathBuf;

/// How fast virtual time runs: a share of the ticks a redraw runs (the machine is deterministic in ticks, so the speed
/// changes how many ticks a redraw runs, never what happens).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum Speed {
    /// One quarter.
    Quarter,
    /// One half.
    Half,
    /// As configured.
    #[default]
    One,
    /// Twice.
    Two,
    /// Four times.
    Four,
}

impl Speed {
    /// All speeds, slowest first.
    pub const ALL: [Self; 5] = [Self::Quarter, Self::Half, Self::One, Self::Two, Self::Four];

    /// `ticks` scaled by this speed (never below 1 for a non-zero `ticks`).
    #[must_use]
    pub fn scale(self, ticks: u32) -> u32 {
        let (n, d) = match self {
            Self::Quarter => (1, 4),
            Self::Half => (1, 2),
            Self::One => (1, 1),
            Self::Two => (2, 1),
            Self::Four => (4, 1),
        };
        if ticks == 0 { 0 } else { (ticks.saturating_mul(n) / d).max(1) }
    }

    /// The label of the menu item.
    #[must_use]
    pub fn label(self) -> &'static str {
        match self {
            Self::Quarter => "x1/4",
            Self::Half => "x1/2",
            Self::One => "x1",
            Self::Two => "x2",
            Self::Four => "x4",
        }
    }
}

/// One thing the loop can be asked to do.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Command {
    /// Stop virtual time.
    Pause,
    /// Let virtual time run.
    Resume,
    /// Pause if running, resume if paused (key T).
    TogglePause,
    /// Back to the state right after the start-up settle.
    Reset,
    /// While paused: run this many redraws' worth of ticks and stay paused.
    Step(u32),
    /// Set the speed.
    Speed(Speed),
    /// Save to a slot (`None`: the current one, key F5).
    SaveSlot(Option<u8>),
    /// Load from a slot (`None`: the current one, key F9).
    LoadSlot(Option<u8>),
    /// Move the current slot by this much (keys F6, F7).
    PickSlot(i8),
    /// Back to the previous automatic checkpoint (key R).
    Rewind,
    /// Save the window frame (key F12).
    Screenshot,
    /// Write a flight-recorder report now (key F8).
    WriteReport,
    /// Reveal the last report file.
    ShowReport,
    /// Run another firmware image (the loader refuses what it does not accept).
    SelectFirmware(PathBuf),
    /// Scan the firmware folder again.
    Rescan,
    /// Show or hide the key help (key H).
    Help,
    /// Open or close the drawn menu (key M).
    ToggleMenu,
    /// Change the zoom of the picture in the window (keys + - 0, the View menu).
    Zoom(Zoom),
    /// Switch between nearest-neighbour and smooth scaling (key Z).
    Smooth,
    /// Leave.
    Quit,
    /// A verb of the Source menu on a port.
    Source {
        /// Port name of the source map (`dp1`).
        port: String,
        /// What to do.
        verb: Verb,
    },
    /// Replay an `emu.source/1` file.
    OpenSource(PathBuf),
    /// Show the engine's picture or the draw hooks' (key E).
    ToggleEngine,
    /// Open or close the panel of what the opt-in models found (key I).
    ToggleFindings,
    /// Post a named board event.
    PostEvent(String),
    /// Boot again with this settings profile (`None`: the firmware's defaults).
    SelectProfile(Option<PathBuf>),
}

/// A zoom choice.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Zoom {
    /// This many whole points per frame pixel.
    Times(u8),
    /// One step up.
    In,
    /// One step down.
    Out,
    /// Fit the window, aspect kept.
    Fit,
}

/// What a command asks the backend to do beyond the loop.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Outcome {
    /// Nothing more.
    Done,
    /// Close the window.
    Exit,
    /// Load this image (the backend owns the loader) and swap the loop over it.
    Firmware(PathBuf),
    /// Show this file in the file manager.
    Reveal(PathBuf),
    /// Load the running image again with this settings profile.
    Profile(Option<PathBuf>),
}

/// The command of a keyboard key (the loop's own keys, not the monitor's buttons).
#[must_use]
pub fn keymap(k: Key) -> Option<Command> {
    Some(match k {
        Key::Char('h') => Command::Help,
        Key::Char('t') => Command::TogglePause,
        Key::Char('r') => Command::Rewind,
        Key::Char('m') => Command::ToggleMenu,
        Key::Char('+' | '=') => Command::Zoom(Zoom::In),
        Key::Char('-') => Command::Zoom(Zoom::Out),
        Key::Char('0') => Command::Zoom(Zoom::Fit),
        Key::Char('z') => Command::Smooth,
        Key::Char('e') => Command::ToggleEngine,
        Key::Char('i') => Command::ToggleFindings,
        Key::F(5) => Command::SaveSlot(None),
        Key::F(6) => Command::PickSlot(-1),
        Key::F(7) => Command::PickSlot(1),
        Key::F(8) => Command::WriteReport,
        Key::F(9) => Command::LoadSlot(None),
        Key::F(12) => Command::Screenshot,
        _ => return None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn speeds_scale_and_never_reach_zero() {
        assert_eq!(Speed::Quarter.scale(500), 125);
        assert_eq!(Speed::Four.scale(500), 2000);
        assert_eq!(Speed::Quarter.scale(2), 1);
        assert_eq!(Speed::Half.scale(0), 0);
    }

    #[test]
    fn keys_map_to_the_commands_the_menu_has() {
        assert_eq!(keymap(Key::F(5)), Some(Command::SaveSlot(None)));
        assert_eq!(keymap(Key::Char('t')), Some(Command::TogglePause));
        assert_eq!(keymap(Key::Enter), None);
        assert_eq!(keymap(Key::Char('1')), None);
    }
}
