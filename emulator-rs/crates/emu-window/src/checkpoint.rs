//! What goes over the [`crate::sim::Sim`] boundary: a kept machine state, and what a run of ticks produced.

use crate::sim::Status;
use crate::source_attach::SourceAttach;
use emu_osd::log::Entry;

/// A machine state kept for a later [`Sim::rewind`]: the snapshot, where the OSD log stood, and (from a file) the log.
#[derive(Clone, Debug, Default)]
pub struct Checkpoint {
    /// Virtual ticks at the checkpoint.
    pub tick: u32,
    /// Instructions executed at the checkpoint.
    pub icount: u64,
    /// A key was down.
    pub key_down: bool,
    /// The snapshot bytes.
    pub data: Vec<u8>,
    /// Entries the OSD log had.
    pub log_len: usize,
    /// The whole log, if the checkpoint came from a file (the live log is replaced by it).
    pub log: Option<Vec<Entry>>,
    /// The source schedule and port state of that moment.
    pub source: SourceAttach,
    /// The engine view's layer registers, which a snapshot does not hold (none from a state file).
    pub layers: Option<std::rc::Rc<emu_machine::Gop>>,
}

/// The reply of a [`Sim`] that cannot do it.
pub const UNSUPPORTED: &str = "this emulator side cannot do that";

/// What running some ticks produced.
#[derive(Clone, Debug, Default)]
pub struct Batch {
    /// New log entries (draws, shows, marks) in order.
    pub entries: Vec<Entry>,
    /// State after the ticks.
    pub status: Status,
}
