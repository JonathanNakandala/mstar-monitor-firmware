//! Adapters between the register file and the pieces the machine shares.

use emu_bus::{MmioPort, Region, RegisterFile};
use emu_core::{EmuError, EmuResult, Width};
use emu_devices::gpio_i2c::{BASE, GpioI2c, SIZE};
use std::cell::RefCell;
use std::rc::Rc;

/// The register file shared between the memory map (as a `Region`) and the machine (phase, signal, snapshot).
pub(crate) struct SharedRegs(pub Rc<RefCell<RegisterFile>>);

impl Region for SharedRegs {
    fn size(&self) -> u32 {
        self.0.borrow().size()
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        self.0.borrow_mut().read(offset, width)
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        self.0.borrow_mut().write(offset, width, value)
    }
}

/// The GPIO bytes with the EEPROM on them, as a port of the register file.
pub(crate) struct GpioPort(pub Rc<RefCell<GpioI2c>>);

fn width(size: u32) -> EmuResult<Width> {
    Width::from_bytes(size as usize).ok_or_else(|| EmuError::InvalidArgument(format!("access size {size}")))
}

impl MmioPort for GpioPort {
    fn label(&self) -> &'static str {
        "GPIO I2C EEPROM"
    }

    fn owns(&self, addr: u32) -> bool {
        (BASE..BASE + SIZE).contains(&addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        self.0.borrow_mut().read(addr - BASE, width(size)?)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        self.0.borrow_mut().write(addr - BASE, width(size)?, value)
    }
}
