//! The data the discovery run produces: unknown reads, classes, proposed rows. Plain data; `report` renders it.

use crate::testexpr::Use;

/// What kind of read an unknown register read is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Class {
    /// A loop re-reads it until a bit changes.
    PollWait,
    /// Compared (whole value) against a constant: an identity or version check.
    IdentityCompare,
    /// Masked or compared with a non-identity test and branched on, outside a loop.
    StatusTest,
    /// Read inside the tick handler.
    IsrStatus,
    /// Used (stored, passed on) but never tested near the read.
    Data,
    /// Nothing recognisable follows the read.
    Unknown,
}

impl Class {
    /// The name in the proposal file.
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Self::PollWait => "poll-wait",
            Self::IdentityCompare => "identity-compare",
            Self::StatusTest => "status-test",
            Self::IsrStatus => "isr-status",
            Self::Data => "data",
            Self::Unknown => "unknown",
        }
    }
}

/// How the proposed row answers reads.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Model {
    /// The plain latch (reads give what was written, 0 before): the learn-mode default.
    Latch,
    /// Always this value (a profile `fixed_reads` entry).
    Fixed(u32),
    /// A start bit: set by a write, reads back 0 (a `self-clear:` boot-stub device).
    SelfClear(u32),
}

/// One read of a register the table has no read row for.
#[derive(Clone, Debug)]
pub struct UnknownRead {
    /// 1-based order of first occurrence.
    pub seq: u32,
    /// Register address.
    pub address: u32,
    /// Width in bytes.
    pub width: u8,
    /// pc of the loading instruction.
    pub pc: u32,
    /// The address the routine holding the load returns to (the read is in a getter; the code after the call was analysed too).
    pub caller: Option<u32>,
    /// Instruction count at the read.
    pub icount: u64,
    /// The read happened inside the tick handler (pc is then the handler's tick point, not the load).
    pub in_isr: bool,
    /// The pc was verified to be a load of this width (false after a hook redirect).
    pub exact: bool,
    /// The table already has a read row for it: this is a site that polled it past the poll limit, so the row's model (the
    /// latch) does not satisfy the code.
    pub row_exists: bool,
    /// The run stopped on this read: it was read `poll_stop` times at one site and the model it has (the latch) did not
    /// let the loop go. Whatever the code's test says, the value the run read did not clear the stall.
    pub stalled: bool,
    /// Reads of this address in the run.
    pub count: u64,
    /// Reads at the first pc.
    pub count_at_pc: u64,
    /// Other pcs that read it (at most 8).
    pub other_pcs: Vec<u32>,
    /// The value the first read returned.
    pub value: u32,
    /// The value the last read returned.
    pub last_value: u32,
    /// The firmware also wrote this exact address in the run.
    pub written: bool,
    /// The decoded neighbourhood: the load and the instructions after it up to the next branch.
    pub context: Vec<String>,
    /// What the code does with the value.
    pub usage: Use,
    /// The class.
    pub class: Class,
}

/// A row already present in a known board's table (or profile) for the same address.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Borrowed {
    /// The board id.
    pub board: String,
    /// The row's access text.
    pub access: String,
    /// The row's phase.
    pub phase: String,
    /// A constant that board's profile returns for the address.
    pub fixed: Option<u32>,
    /// A start-bit mask that board's profile models for it.
    pub self_clear: Option<u32>,
}

/// One proposed register-table row. Status is always `proposed` until `--apply`.
#[derive(Clone, Debug)]
pub struct Proposal {
    /// `P` plus the unknown read's order.
    pub id: String,
    /// Register address.
    pub address: u32,
    /// Width of the first read.
    pub width: u8,
    /// `r` or `rw`.
    pub access: &'static str,
    /// Phase text for the row (`stage1`/`stage2`/`app` of the machine, or `discover`).
    pub phase: String,
    /// The class of the read.
    pub class: Class,
    /// The read model.
    pub model: Model,
    /// `I` (derived from the firmware's own code or a known board) or `U` (a default).
    pub grade: char,
    /// A person must look before this is trusted.
    pub needs_review: bool,
    /// Why, in words.
    pub evidence: String,
    /// Matches in known boards.
    pub borrowed: Vec<Borrowed>,
    /// Where the model comes from: `own` or `borrowed:<board>`.
    pub source: String,
    /// The register is on the project's refusal list: nothing is proposed and `--apply` leaves it out.
    pub closed: bool,
}
