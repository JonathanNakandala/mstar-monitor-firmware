//! Read access to the register table a machine learned, for the
//! `registers.json` writer of the CLI. Read only: it changes nothing in a run.

use crate::machine::Machine;
use emu_bus::StrictTable;
use std::collections::BTreeSet;

impl Machine {
    /// A copy of the strict register table as it stands: the entries the machine was built with plus, in learn mode,
    /// every register the run touched that the table did not allow.
    #[must_use]
    pub fn register_table(&self) -> StrictTable {
        self.regs.borrow().strict().table().clone()
    }

    /// Register bytes read before anything wrote them: a read of 0 there is a pure
    /// assumption (`assumed_zero` in `registers.json`).
    #[must_use]
    pub fn read_before_write(&self) -> BTreeSet<u32> {
        self.regs.borrow().read_before_write().clone()
    }

    /// Gives a register a value before the firmware touches it (see `RegisterFile::preset`); in memory only.
    pub fn preset_register(&mut self, addr: u32, size: u32, value: u32) {
        self.regs.borrow_mut().preset(addr, size, value);
    }
}
