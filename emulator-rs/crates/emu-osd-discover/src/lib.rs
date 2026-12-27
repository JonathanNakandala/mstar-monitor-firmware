//! OSD map discovery: finds what an `emu.osd.map/1` document needs (the draw primitive, `ShowWindow`, the UI state byte,
//! the canvas and the OSD resource partitions) in an image that has no hand-made map. Staged, and every field graded:
//! [C] confirmed by a run, [I] inferred, [U] unknown (unknown stays unknown; nothing is guessed).
//!
//! 1. Static (`code`, `feature`, `parts`): decode the application code in RAM after the boot, split it into functions, rank
//!    those whose instruction patterns look like the Dell's draw primitive and `ShowWindow` (a bounded jump table, a rectangle
//!    read as four half words, a bit-set test of a window id), and classify the OSD resource partitions by container structure.
//! 2. Dynamic (`probe`, `roles`, `uistate`, `walk`): hook the top candidates, replay a key walk, and read the register roles
//!    and the UI state byte from what the run shows (calls that follow keys, rectangle-like arguments, a byte that changes with
//!    keys and reverts).
//! 3. Output (`mapout`, `validate`, `report`): a candidate map and a report, written under `.mstarfw/` only, then a check that
//!    replays the walk with the candidate map and tests the draw log for plausibility.
//!
//! The static fingerprints were written from the Dell functions (see `feature`), so the Dell run is a calibration of the whole
//! chain, not an independent test of stage 1; stage 2 is what confirms a candidate.
#![forbid(unsafe_code)]
// Register numbers, pixel coordinates and small counters are the domain's own names; every index is bounded where it is used.
// Shares of a few hundred samples are formed as f64; a stage that reads the walk's results is one long function by nature.
#![allow(
    clippy::many_single_char_names,
    clippy::similar_names,
    clippy::indexing_slicing,
    clippy::cast_precision_loss,
    clippy::too_many_lines
)]

pub mod argflow;
pub mod cellosd;
pub mod choose;
pub mod cli;
pub mod code;
pub mod feature;
pub mod fingerprint;
pub mod gop;
pub mod gopout;
pub mod gopwalk;
pub mod mapout;
pub mod menutext;
pub mod parts;
pub mod pipeline;
pub mod probe;
pub mod report;
pub mod roles;
pub mod sink;
pub mod textsource;
pub mod uistate;
pub mod validate;
pub mod walk;

/// How well a finding is established.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Grade {
    /// Confirmed by a run.
    C,
    /// Inferred.
    I,
    /// Unknown.
    U,
}

impl Grade {
    /// The one-letter name.
    #[must_use]
    pub const fn letter(self) -> &'static str {
        match self {
            Self::C => "C",
            Self::I => "I",
            Self::U => "U",
        }
    }
}

/// One graded value with the evidence behind it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Found<T> {
    /// The value, `None` when unknown.
    pub value: Option<T>,
    /// Grade.
    pub grade: Grade,
    /// Where it comes from, or why it is unknown.
    pub evidence: String,
}

impl<T> Found<T> {
    /// A found value.
    pub fn new(value: T, grade: Grade, evidence: impl Into<String>) -> Self {
        Self { value: Some(value), grade, evidence: evidence.into() }
    }

    /// An unknown, with the reason.
    pub fn unknown(why: impl Into<String>) -> Self {
        Self { value: None, grade: Grade::U, evidence: why.into() }
    }
}
