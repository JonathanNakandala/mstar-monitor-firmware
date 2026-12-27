//! The input and source event model: the machine side. What an event does is data in the board profile
//! (`board::events`), when it happens is a [`Schedule`] (file `emu.events/1`), and this module applies it, the same way
//! for every board. See `emulator-rs/docs/events.md`.
//!
//! Files: `schedule` (the file), `runtime` (cursors, level bytes, log, trailer format), `apply` (the `Machine` side),
//! `trailer` (event state without a schedule, snapshot and restore).

mod apply;
mod ddc;
mod ddc_tap;
mod runtime;
mod schedule;
mod sequence;
mod span_guard;
mod trailer;

pub use ddc_tap::{ReplyTap, TxTap, read_frame};
pub(crate) use runtime::EventRuntime;
pub use runtime::Fired;
pub use schedule::{Clock, Entry, SCHEDULE_SCHEMA, Schedule};
pub(crate) use sequence::SeqCell;
pub use span_guard::{SOURCE_LOWERED, check_lowered_row, check_lowered_schedule, check_row, check_schedule};
pub use trailer::EventState;
