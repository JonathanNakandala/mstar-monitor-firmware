//! Opt-in stack-depth and stack-misuse monitor. Docs: `emulator-rs/docs/stack_monitor.md`.
//!
//! An observer only: it sees every completed instruction and every successful load and store (`CpuMemory::insn_done`) and
//! changes nothing. Blocks, ticks and state are those of a run without it. With no monitor attached the executor asks one
//! question per block.
//!
//! Files: `monitor` (the state machine: stack pointer and contexts), `calls` (the shadow stack), `access` (the rules for one load or store),
//! `cells` (which stack bytes were written, which hold saved registers), `report` (results), `tests`.
//!
//! What it cannot see [C: by construction]: stores made by hooks and by the DMA engine (a stack buffer filled that way
//! reads as never written), and interrupts the emulator does not deliver (only the timer tick is).

mod access;
mod calls;
mod cells;
mod monitor;
mod report;
#[cfg(test)]
mod tests;

use crate::board::Board;
use crate::machine::Machine;

pub(crate) use monitor::Monitor;
pub use report::{ContextUse, Finding, FunctionUse, Kind, StackReport};

/// One stack of the firmware.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StackRegion {
    /// Name in the report (`main`, `boot`).
    pub name: String,
    /// Lowest address of the stack.
    pub low: u32,
    /// The stack pointer of the empty stack.
    pub high: u32,
    /// Nothing but this stack lives in `[low, high)`: stores below r1 are checked and leaving it is a finding.
    pub exclusive: bool,
    /// The instruction that moves r1 to the top of this stack. When it runs, `high` becomes the new r1 (the size stays).
    pub arm_pc: Option<u32>,
}

/// What to check.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct StackConfig {
    /// The known stacks; none means depth only, no overflow check.
    pub regions: Vec<StackRegion>,
    /// Code ranges `[lo, hi)` under test (a patch cave): per-function frame use, caller-frame and read-before-write rules.
    pub ranges: Vec<(u32, u32)>,
    /// Bytes the firmware's own exception stub puts on the interrupted stack before it calls the tick handler. The nested
    /// delivery does not run the stub, so the report adds them.
    pub stub_frame: u32,
}

impl StackConfig {
    /// The stacks the board's profile names (its `stack` group), none for a board without the group.
    #[must_use]
    pub fn for_board(board: &Board) -> Self {
        board.stack.clone().unwrap_or_default()
    }
}

impl Machine {
    /// Starts watching the stack from the current state (replaces a monitor already there).
    pub fn start_stack_monitor(&mut self, config: StackConfig) {
        let r = self.cpu.r;
        self.set_stack_monitor(Some(Box::new(Monitor::new(config, &r))));
    }

    /// The results so far; `None` without a monitor.
    #[must_use]
    pub fn stack_report(&mut self) -> Option<StackReport> {
        self.stack_monitor().map(Monitor::report)
    }

    /// Removes the monitor and returns its results.
    pub fn stop_stack_monitor(&mut self) -> Option<StackReport> {
        let report = self.stack_report();
        self.set_stack_monitor(None);
        report
    }
}
