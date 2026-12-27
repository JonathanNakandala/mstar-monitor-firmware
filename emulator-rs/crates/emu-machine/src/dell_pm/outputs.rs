//! The pins that drive the power LED and supply rails, as the two programs left them. Register values only: what a pin
//! is wired to is inferred, and nothing was measured on a monitor.

use super::{ApState, DellSystem};
use emu_bus::Kind;

/// A snapshot of the output pins. `None`: the program in charge has not written the pin in this run.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Outputs {
    /// Register `0x42C` bit 0: the power LED is enabled [I].
    pub led_on: bool,
    /// Register `0x591`: LED PWM duty. In standby the 8051's timer interrupt steps it through the table at code
    /// `0x28FC` [C]; that this is the breathing LED is [I]. It keeps stepping while [`Outputs::led_on`] is false.
    pub led_duty: u8,
    /// Register `0x42C` bits 1, 2, 4, 5, 7: USB hub power, reset and port select, raw [I].
    pub hub: u8,
    /// Register `0x434` bit 7 (enable `0x436` bit 7): a supply rail; which one is unknown. The application drives it
    /// high at each start, the 8051 low in standby and off [C].
    pub rail_434_7: Option<bool>,
    /// Register `0x434` bit 6: LCD panel / timing controller supply [I, strong]. Application only.
    pub panel_supply: Option<bool>,
    /// Register `0x420` bit 7: fan switch [I, strong]. Application only; its request input is not modelled and reads
    /// "on" by default, so this says nothing about a monitor's fan.
    pub fan: Option<bool>,
}

impl DellSystem {
    /// What the application last wrote to register `number`.
    fn application_register(&self, number: u32) -> Option<u8> {
        let address = 0xA000_0000 + 2 * number - (number & 1);
        let probe = self.machine.regs.borrow().probe(address, 1, Kind::Read, false);
        (probe.written > 0).then_some(probe.latched as u8)
    }

    /// The output pins now.
    #[must_use]
    pub fn outputs(&self) -> Outputs {
        let pm = self.pm();
        let pin = |number, bit: u8| self.application_register(number).map(|v| v & bit != 0);
        // While the application runs its own write is the newer one; held, it is the 8051's.
        let rail_434_7 = match self.ap {
            ApState::Held => (pm.get(0x436) & 0x80 == 0).then(|| pm.get(0x434) & 0x80 != 0),
            _ => pin(0x434, 0x80),
        };
        Outputs {
            led_on: pm.get(0x42C) & 0x01 != 0,
            led_duty: pm.get(0x591),
            hub: pm.get(0x42C) & 0xB6,
            rail_434_7,
            panel_supply: pin(0x434, 0x40),
            fan: pin(0x420, 0x80),
        }
    }
}
