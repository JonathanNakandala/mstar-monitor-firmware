//! What the end of a run looks like (D4): was the bus still active, and how many distinct code blocks ran in the last
//! window. A run that ends in a handful of blocks with no register access is parked (a bus-silent wait), not stalled on a
//! register, and `emu discover` says so instead of leaving it to be inferred from the hook candidates.

use std::collections::{HashMap, HashSet};

/// The window (instructions) the end of the run is judged over.
pub(crate) const TAIL_WINDOW: u64 = 1_000_000;
/// At most this many distinct block entries in the window make a closed loop.
pub(crate) const CLOSED_BLOCKS: usize = 64;

/// How the run ended, judged over the last window.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum State {
    /// The run was shorter than one window: nothing to judge.
    Short,
    /// A closed loop with no register access in the window: a bus-silent wait (a flag, timer or interrupt that is not a register).
    Parked,
    /// A closed loop that still reads or writes registers: a spin on a register or a poll.
    Spinning,
    /// The code kept moving through many blocks.
    Running,
}

impl State {
    /// The word in the report.
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Self::Short => "short",
            Self::Parked => "parked",
            Self::Spinning => "spinning",
            Self::Running => "running",
        }
    }
}

/// The end-of-run summary.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Tail {
    /// Instruction count (from the start of the run) of the last register access, if any.
    pub last_bus: Option<u64>,
    /// Distinct block entries over the last one to two windows.
    pub distinct_blocks: usize,
    /// The judgement.
    pub state: State,
    /// The register read most often in the last one to two windows: address, pc, reads.
    pub busiest: Option<(u32, u32, u64)>,
}

/// The accumulator (block entries of the current and the previous window).
#[derive(Default)]
pub(crate) struct TailTracker {
    cur: HashSet<u32>,
    prev: HashSet<u32>,
    reads: HashMap<(u32, u32), u64>,
    before: HashMap<(u32, u32), u64>,
    start: u64,
    last_bus: Option<u64>,
}

impl TailTracker {
    /// One pass of the run loop: the block at `pc`, `rel` instructions into the run, `bus` if it accessed registers.
    pub(crate) fn pass(&mut self, pc: u32, rel: u64, bus: bool) {
        if rel - self.start >= TAIL_WINDOW {
            self.prev = std::mem::take(&mut self.cur);
            self.before = std::mem::take(&mut self.reads);
            self.start = rel;
        }
        self.cur.insert(pc);
        if bus {
            self.last_bus = Some(rel);
        }
    }

    /// A register read by the block just passed.
    pub(crate) fn read(&mut self, address: u32, pc: u32) {
        *self.reads.entry((address, pc)).or_insert(0) += 1;
    }

    pub(crate) fn finish(&self, icount: u64) -> Tail {
        let distinct_blocks = self.cur.union(&self.prev).count();
        let silent = self.last_bus.is_none_or(|b| b + TAIL_WINDOW <= icount);
        let state = if icount < TAIL_WINDOW {
            State::Short
        } else if distinct_blocks > CLOSED_BLOCKS {
            State::Running
        } else if silent {
            State::Parked
        } else {
            State::Spinning
        };
        let count = |k: &(u32, u32)| self.reads.get(k).copied().unwrap_or(0) + self.before.get(k).copied().unwrap_or(0);
        let busiest = self
            .reads
            .keys()
            .map(|k| (count(k), std::cmp::Reverse(*k)))
            .max()
            .map(|(n, std::cmp::Reverse((address, pc)))| (address, pc, n));
        Tail { last_bus: self.last_bus, distinct_blocks, state, busiest }
    }
}
