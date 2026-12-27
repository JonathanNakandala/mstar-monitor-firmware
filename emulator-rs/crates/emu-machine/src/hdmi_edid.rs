//! The external HDMI EDID EEPROMs on a machine: attach the pad-level model, boot, read what the firmware's
//! bit-bang programmer stored.

use crate::machine::Machine;
use emu_devices::hdmi_edid::{HdmiEdid, HdmiEdidPort};
use std::cell::RefCell;
use std::rc::Rc;

impl Machine {
    /// Puts the HDMI DDC pads (`0xA0000900-90C`, the select bits, the enable window) on the register bus with a
    /// 24C02-class part behind each bank of each port, and returns the handle to read them back. Attach the settings
    /// EEPROM first ([`Machine::attach_eeprom`]): the bank-select bits are read from its GPIO window; without it every
    /// port selects the HDR bank. Attach before the boot that should be observed. By default the first-boot gate stays
    /// closed (cable-detect bits 0, as before); [`HdmiEdid::set_no_cable`] opens it (a harness override).
    pub fn attach_hdmi_edid(&mut self) -> Rc<RefCell<HdmiEdid>> {
        let mut pads = HdmiEdid::new();
        if let Some(gpio) = &self.eeprom {
            let gpio = Rc::clone(gpio);
            pads.set_select_source(Box::new(move || gpio.borrow().latch(0)));
        }
        let pads = Rc::new(RefCell::new(pads));
        self.add_port(Box::new(HdmiEdidPort(Rc::clone(&pads))));
        pads
    }
}
