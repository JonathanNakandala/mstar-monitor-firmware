//! Register behaviour rules: what a register does beyond latching.
//!
//! A [`RegisterRule`] hooks three points of `RegisterFile` (the order is Python `Bus.read`/`Bus.write`):
//! `read` may answer instead of the latch (read-only registers, status words, DMA results), `clear_mask` removes bits
//! from the latched value (self-clearing strobes), `write` runs after the value is latched (remap, DMA start).
//! One rule per file; a new behaviour adds a file and one line in [`boot_rules`].

mod bdma;
mod fixed;
mod poll;
mod remap;
mod self_clear;

pub use bdma::{BDMA, BDMA_MODE, BDMA_STATUS, BdmaEngine, BdmaRule, UnmodelledBdma};
pub use fixed::FixedRead;
pub use poll::{AddrHasher, POLL_LIMIT, PollGuard};
pub use remap::{REMAP_CONTROL, REMAP_VALUE, RemapRule, WINDOW_BASE, WINDOW_VALUE};
pub use self_clear::{SelfClearDocumented, SelfClearStart};

use crate::{DocumentedData, LatchView, MapControl};
use emu_core::EmuResult;

/// What a rule may look at.
pub struct RuleCtx<'a> {
    /// The latched bytes (with the XC sub-bank window).
    pub latch: &'a dyn LatchView,
    /// The boot phase label (`stage1`, `stage2`, `app`).
    pub phase: &'a str,
}

/// A register behaviour. All methods default to "no effect".
pub trait RegisterRule {
    /// Short name for traces.
    fn name(&self) -> &'static str;

    /// Start addresses this rule owns. They need no table entry and are not counted as read-before-write (Python
    /// `SPECIAL`).
    fn special(&self) -> Vec<u32> {
        Vec::new()
    }

    /// The access start addresses this rule can react to, as inclusive `(first, last)` ranges: for any other address
    /// of an access of 1 to 4 bytes, [`RegisterRule::read`] answers `None`, [`RegisterRule::clear_mask`] is 0 and
    /// [`RegisterRule::write`] does nothing, and the register file serves it as a plain latch without asking. `None`
    /// (the default) means any address, the safe answer for a rule that does not say.
    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        None
    }

    /// An answer that replaces the latched value and skips the poll limit.
    ///
    /// # Errors
    /// Whatever the register refuses.
    fn read(&mut self, _addr: u32, _size: u32, _cx: &RuleCtx<'_>) -> EmuResult<Option<u32>> {
        Ok(None)
    }

    /// Bits of the latched value of an access of `size` bytes at `addr` that read as 0 (already shifted into place).
    fn clear_mask(&self, _addr: u32, _size: u32, _cx: &RuleCtx<'_>) -> u32 {
        0
    }

    /// Called after the value has been latched.
    ///
    /// # Errors
    /// Whatever the register refuses.
    fn write(&mut self, _addr: u32, _size: u32, _value: u32, _cx: &RuleCtx<'_>) -> EmuResult<()> {
        Ok(())
    }
}

/// Claims for rules that react to exact start addresses only.
#[must_use]
pub fn exact(addrs: impl IntoIterator<Item = u32>) -> Option<Vec<(u32, u32)>> {
    Some(addrs.into_iter().map(|a| (a, a)).collect())
}

/// The rules of `devices.Bus` as the boot sees them, in Python order. `bdma` is the DMA engine (task D implements it;
/// [`UnmodelledBdma`] refuses to start).
#[must_use]
pub fn boot_rules(control: MapControl, bdma: Box<dyn BdmaEngine>, docs: &DocumentedData) -> Vec<Box<dyn RegisterRule>> {
    boot_rules_with(control, bdma, docs, FixedRead::boot())
}

/// As [`boot_rules`] with the fixed-read status registers of a board profile instead of the Dell ones.
#[must_use]
pub fn boot_rules_with(
    control: MapControl,
    bdma: Box<dyn BdmaEngine>,
    docs: &DocumentedData,
    fixed: FixedRead,
) -> Vec<Box<dyn RegisterRule>> {
    vec![
        Box::new(BdmaRule::new(bdma)),
        Box::new(RemapRule::new(control)),
        Box::new(fixed),
        Box::new(SelfClearStart::boot()),
        Box::new(SelfClearDocumented::new(docs)),
    ]
}
