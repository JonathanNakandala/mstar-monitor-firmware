//! HDMI and input scenarios on the machine: attach, tick delivery and the access log. Additive: a machine with
//! no scenario attached behaves exactly as before (no rule, no tick work).

use crate::machine::Machine;
use emu_devices::scenario::{Scenario, ScenarioHandle, ScenarioRule, Served};
use std::collections::BTreeMap;

impl Machine {
    /// Attaches a scenario: a register rule that answers the bytes the scenario owns (before the latch and the signal
    /// overlay) and the timeline, driven by delivered ticks. Every row is `proposed`: values are derived, not measured.
    /// Attach after the boot reached the application to keep the boot itself untouched; a scenario is build configuration
    /// like the hooks and is not part of a snapshot.
    pub fn attach_scenario(&mut self, scenario: Scenario) -> ScenarioHandle {
        let handle = scenario.start();
        if let Ok(now) = self.now() {
            handle.borrow_mut().set_origin(now);
        }
        self.regs.borrow_mut().add_rule(Box::new(ScenarioRule::new(ScenarioHandle::clone(&handle))));
        self.scenario = Some(ScenarioHandle::clone(&handle));
        handle
    }

    /// The attached scenario, if any.
    #[must_use]
    pub fn scenario(&self) -> Option<&ScenarioHandle> {
        self.scenario.as_ref()
    }

    /// Bytes served from a proposed scenario row so far (byte address to what was served and how often).
    #[must_use]
    pub fn scenario_log(&self) -> BTreeMap<u32, Served> {
        self.scenario.as_ref().map(|s| s.borrow().log().entries().clone()).unwrap_or_default()
    }

    /// Register bytes the firmware touched so far, with whether each was read and written (strict mode's record; the gap
    /// list of a scenario run is this minus the table and the bytes the scenario serves).
    #[must_use]
    pub fn registers_used(&self) -> BTreeMap<u32, (bool, bool)> {
        self.regs.borrow().strict().used().clone()
    }

    /// Called after each delivered tick: runs the timeline and carries out what it asks of the machine.
    pub(crate) fn scenario_tick(&mut self) {
        let Some(s) = self.scenario.clone() else { return };
        let Ok(now) = self.now() else { return };
        let elapsed = now.wrapping_sub(s.borrow().origin_time());
        let requests = s.borrow_mut().advance_to(elapsed);
        if requests.detach_dp {
            self.detach_signal();
        }
    }
}
