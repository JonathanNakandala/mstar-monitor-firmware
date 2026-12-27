//! Opt-in trust report: for chosen address ranges, what ran, which branches, which values the emulator
//! made up or assumed, and which register writes nothing consumes. Interface and field meanings:
//! `emulator-rs/docs/trust_report.md`.
//!
//! An observer only, on the same path as the stack monitor: blocks, ticks and state are those of a run without it.
//!
//! Files: `recorder` (scope, coverage, branches, calls), `access` (where a value came from, data-flow marks), `report`
//! (the `emu.trust/1` document), `run_notes` (run-wide assumptions, hooks), `render` (the text).

mod access;
mod recorder;
mod render;
mod report;
mod run_notes;

use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};

pub(crate) use recorder::Recorder;
pub use report::TrustReport;

/// The most ranges of one report.
const MAX_RANGES: usize = 16;
/// The most bytes all ranges cover together.
const MAX_BYTES: u64 = 0x4_0000;

/// What to report on.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct TrustConfig {
    /// Code ranges `[lo, hi)` in RAM: the patched function or replaced bytes, and the cave.
    pub ranges: Vec<(u32, u32)>,
}

impl TrustConfig {
    /// Parses `LO:HI` items (hex with `0x`, or decimal).
    ///
    /// # Errors
    /// `InvalidArgument` for a text that is not a range.
    pub fn parse(items: &[String]) -> EmuResult<Self> {
        let number = |t: &str| {
            let t = t.trim().replace('_', "");
            t.strip_prefix("0x").map_or_else(|| t.parse().ok(), |h| u32::from_str_radix(h, 16).ok())
        };
        let ranges = items
            .iter()
            .map(|text| {
                text.split_once(':')
                    .and_then(|(lo, hi)| Some((number(lo)?, number(hi)?)))
                    .ok_or_else(|| EmuError::InvalidArgument(format!("{text:?}: expected LO:HI")))
            })
            .collect::<EmuResult<_>>()?;
        let config = Self { ranges };
        config.check()?;
        Ok(config)
    }

    fn check(&self) -> EmuResult<()> {
        let bytes: u64 = self.ranges.iter().map(|(lo, hi)| u64::from(hi.saturating_sub(*lo))).sum();
        let ordered = self.ranges.iter().all(|(lo, hi)| lo < hi && *hi <= 0x1000_0000);
        if self.ranges.is_empty() || self.ranges.len() > MAX_RANGES || !ordered || bytes > MAX_BYTES {
            return Err(EmuError::InvalidArgument(format!(
                "trust: 1 to {MAX_RANGES} RAM ranges LO:HI with LO < HI, at most {MAX_BYTES:#x} bytes together"
            )));
        }
        Ok(())
    }
}

impl Machine {
    /// Starts recording from the current state (replaces a recorder already there).
    ///
    /// # Errors
    /// `InvalidArgument` for bad ranges.
    pub fn start_trust(&mut self, config: TrustConfig) -> EmuResult<()> {
        config.check()?;
        let recorder = Recorder::new(config, std::rc::Rc::clone(&self.regs), &self.board);
        self.set_trust(Some(Box::new(recorder)));
        Ok(())
    }

    /// The report so far; `None` without a recorder.
    #[must_use]
    pub fn trust_report(&mut self) -> Option<TrustReport> {
        let recorder = self.take_trust()?;
        let mut report = report::build(self, &recorder);
        if let Some(cache) = self.dcache_report() {
            let inside = cache.findings.iter().filter(|f| f.touches(&recorder.ranges)).count();
            report.note_run(format!(
                "data-cache checker: {} findings, {inside} with an instruction in these ranges",
                cache.findings.len()
            ));
        }
        self.set_trust(Some(recorder));
        Some(report)
    }

    /// Removes the recorder and returns its report.
    pub fn stop_trust(&mut self) -> Option<TrustReport> {
        let report = self.trust_report();
        self.set_trust(None);
        report
    }
}
