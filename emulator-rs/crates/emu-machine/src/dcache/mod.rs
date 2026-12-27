//! Opt-in data-cache coherence checker. Docs: `emulator-rs/docs/dcache.md`.
//!
//! The emulator has no data cache. This observer keeps, per 16-byte line, whether the core holds it and whether it has
//! stores not yet written back, and reports where a hardware engine would see (or destroy) something else than the code
//! expects. It changes nothing in the run. It over-approximates: no line is ever evicted.

mod model;
mod monitor;
mod report;
#[cfg(test)]
mod tests;

use crate::machine::Machine;

pub(crate) use monitor::Monitor;
pub use report::{DcacheReport, Finding, Kind, Traffic};

/// What to check.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct DcacheConfig {
    /// DRAM ranges `[lo, hi)` (physical) that hardware reads all the time (a displayed buffer): unflushed stores left in
    /// them when the report is made are findings.
    pub scanout: Vec<(u32, u32)>,
}

impl Machine {
    /// Starts checking from the current state (replaces a checker already there). Stores made before the start are not
    /// known, so start at power-on or well before the code under test.
    pub fn start_dcache(&mut self, config: DcacheConfig) {
        // the old one switches the engine log off when dropped, so it goes first
        self.set_dcache(None);
        let sr = self.cpu.sprs.get(emu_aeon_exec::spr::SR);
        let monitor = Monitor::new(self.map.dram(), self.map.control(), sr, config.scanout);
        self.set_dcache(Some(Box::new(monitor)));
    }

    /// The results so far; `None` without a checker.
    #[must_use]
    pub fn dcache_report(&mut self) -> Option<DcacheReport> {
        self.dcache_monitor().map(Monitor::report)
    }

    /// Removes the checker and returns its results.
    pub fn stop_dcache(&mut self) -> Option<DcacheReport> {
        let report = self.dcache_report();
        self.set_dcache(None);
        report
    }

    /// Attaches the 2D engine model (`emu_devices::ge`), which a plain machine does not have; its drawing changes DRAM,
    /// so the run is no longer that of a machine without it. Best done at power-on.
    pub fn attach_ge(&mut self) {
        let state = std::rc::Rc::default();
        self.add_port(Box::new(emu_devices::ge::Ge::new(self.map.dram(), state)));
    }
}
