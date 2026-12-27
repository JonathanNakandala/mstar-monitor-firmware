//! Access to the attached EEPROM chip, for fault runs ([`emu_devices::eeprom::Part`]).

use crate::Machine;
use emu_devices::eeprom::I2cEeprom;

impl Machine {
    /// Runs `f` on the EEPROM chip; `None` if none is attached.
    pub fn with_eeprom<R>(&mut self, f: impl FnOnce(&mut I2cEeprom) -> R) -> Option<R> {
        self.eeprom.as_ref().map(|port| f(port.borrow_mut().slave_mut()))
    }
}
