//! The `SoC` EDID SRAM write window on a machine: attach it, boot, read what the firmware stored.

use crate::machine::Machine;
use emu_devices::edid_sram::{EdidSram, EdidSramPort};
use std::cell::RefCell;
use std::rc::Rc;

impl Machine {
    /// Puts the EDID SRAM write window (`0x3E4B`, `0x3E4C`, `0x3E43`, `0x3EEB`) on the register bus and returns the
    /// handle to read it back. Attach before the boot that should be observed; read-only model, no host side.
    pub fn attach_edid_sram(&mut self) -> Rc<RefCell<EdidSram>> {
        let sram = Rc::new(RefCell::new(EdidSram::new()));
        self.add_port(Box::new(EdidSramPort(Rc::clone(&sram))));
        sram
    }
}

/// First built-in default EDID of the Dell application in memory (id 0x0d; label 0x3e674a is a run-time address) [C].
pub const EDID_DEFAULTS: u32 = 0x3E_674A;
/// The ids of the 16 built-in defaults in memory order, 256 bytes (two blocks) each [C].
pub const EDID_DEFAULT_IDS: [u8; 16] =
    [0x0d, 0x0e, 0x0f, 0x10, 0x17, 0x18, 0x19, 0x1a, 0x37, 0x38, 0x39, 0x3a, 0x41, 0x42, 0x43, 0x44];

impl Machine {
    /// The 256-byte built-in default EDID `id` of the Dell application as it stands in memory now (a booted machine;
    /// `None` for an id the table does not have or memory that is not there).
    #[must_use]
    pub fn edid_default(&self, id: u8) -> Option<Vec<u8>> {
        let n = u32::try_from(EDID_DEFAULT_IDS.iter().position(|x| *x == id)?).ok()?;
        self.read_memory(EDID_DEFAULTS + 0x100 * n, 256).ok()
    }
}
