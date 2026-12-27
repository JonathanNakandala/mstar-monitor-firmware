//! The scenario as a register rule: the register file asks it before the latch, so its bytes win over the plain latch and
//! over the `DisplayPort` overlay, and only the bytes it owns are touched.

use super::core::Core;
use emu_bus::rules::{RegisterRule, RuleCtx};
use emu_core::EmuResult;
use std::cell::RefCell;
use std::rc::Rc;

/// A scenario shared between the register rule (loads and stores) and the machine (ticks, log).
pub type ScenarioHandle = Rc<RefCell<Core>>;

/// The rule on the register file.
pub struct ScenarioRule {
    core: ScenarioHandle,
}

impl ScenarioRule {
    /// A rule serving `core`.
    #[must_use]
    pub fn new(core: ScenarioHandle) -> Self {
        Self { core }
    }
}

impl RegisterRule for ScenarioRule {
    fn name(&self) -> &'static str {
        "scenario"
    }

    fn special(&self) -> Vec<u32> {
        self.core.borrow().owned()
    }

    fn read(&mut self, addr: u32, size: u32, cx: &RuleCtx<'_>) -> EmuResult<Option<u32>> {
        Ok(self.core.borrow_mut().read(addr, size, cx.latch))
    }

    fn write(&mut self, addr: u32, size: u32, value: u32, _cx: &RuleCtx<'_>) -> EmuResult<()> {
        self.core.borrow_mut().write(addr, size, value);
        Ok(())
    }
}
