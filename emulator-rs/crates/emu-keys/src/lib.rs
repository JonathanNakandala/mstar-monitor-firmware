//! Key-script session driver: key commands from a script or a terminal become `emu.events/1` events on the
//! machine's existing event machinery (`Machine::post_event`), and time advances in virtual-tick slices (never wall time),
//! so a script replays to the same states. Board-neutral: the key names are the board's own `key_press_*` events.
#![forbid(unsafe_code)]

mod drive;
pub mod keymap;
pub mod script;

pub use drive::{DELL_UI_NAMES, Driver, Observed, Probe, Record};
pub use script::{Cmd, parse, parse_line};
