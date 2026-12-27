//! Attaching a lowered source schedule to a machine, the way `emu run --source` does it: the board's event names, then the
//! refused-span guard for lowered rows (`check_lowered_schedule`), then `attach_events`. Used by the window and by
//! `emu restore` of a state file saved while a schedule was attached.

use emu_machine::Machine;
use emu_machine::events::{Schedule, check_lowered_schedule};

/// What a checkpoint or state file keeps about the sources besides the machine snapshot.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct SourceAttach {
    /// The `emu.events/1` document attached to the machine, if any (a snapshot needs the same one to restore).
    pub schedule: Option<String>,
    /// The window's port state ([`crate::source_panel::Panel::note`]).
    pub note: String,
}

impl SourceAttach {
    /// The `source` object of a state file's side-car JSON.
    #[must_use]
    pub fn to_json(&self) -> serde_json::Value {
        serde_json::json!({"schedule": self.schedule, "note": self.note})
    }

    /// Reads the `source` object of a side-car; a side-car without one has no schedule.
    #[must_use]
    pub fn from_side_car(side: &serde_json::Value) -> Self {
        let s = &side["source"];
        Self {
            schedule: s["schedule"].as_str().map(str::to_owned),
            note: s["note"].as_str().unwrap_or_default().to_owned(),
        }
    }
}

/// Attaches `schedule` (an `emu.events/1` document) after the refused-span check.
///
/// # Errors
/// An event the board does not have, a refused row, or a board without a tick word.
pub fn attach(m: &mut Machine, schedule: &str) -> Result<(), String> {
    let b = m.board();
    let parsed = Schedule::parse(schedule, &b.id, &b.events).map_err(|e| e.to_string())?;
    check_lowered_schedule(&b.id, &parsed).map_err(|e| e.to_string())?;
    m.attach_events(&parsed).map_err(|e| e.to_string())
}
