//! Putting the 8051 next to a machine.

use super::DellPm;
use super::port::ApPort;
use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};
use std::rc::Rc;

impl Machine {
    /// Puts `pm` next to this machine: its registers go onto the register file and it runs with the ticks (or the
    /// jitter schedule). Attach the EEPROM first and attach this before the application runs its main loop.
    ///
    /// # Errors
    /// `InvalidArgument` if a PM link or an 8051 is already attached.
    pub fn attach_dell_pm(&mut self, mut pm: DellPm) -> EmuResult<()> {
        if self.dell_pm.is_some() || self.pm_link.is_some() {
            return Err(EmuError::InvalidArgument("a PM is already attached".into()));
        }
        pm.delayed_seen = self.shared.delayed.get();
        pm.eeprom.clone_from(&self.eeprom);
        self.regs.borrow_mut().add_port(Box::new(ApPort(Rc::clone(&pm.shared))));
        self.dell_pm = Some(pm);
        Ok(())
    }

    /// The attached 8051.
    #[must_use]
    pub fn dell_pm(&self) -> Option<&DellPm> {
        self.dell_pm.as_ref()
    }

    /// The attached 8051, mutable.
    pub fn dell_pm_mut(&mut self) -> Option<&mut DellPm> {
        self.dell_pm.as_mut()
    }
}
