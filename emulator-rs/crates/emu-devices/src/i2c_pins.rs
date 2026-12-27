//! A pin-level front end for the simulated bus: the same GPIO bytes the firmware bit-bangs the EEPROM with
//! (`0xA0000840` output enable, `+4` level, `+8` input; clock bit 4, data bit 5, see [`crate::gpio_i2c`]), but with any
//! [`I2cSlave`] behind them instead of the one EEPROM. The KTC/GP27U `hwi2c.c` driver is this kind of master [C].
//! The decoder follows the lines: start/stop on SDA edges while SCL is high, bits sampled on SCL rising, the slave's
//! ACK and data bits driven after SCL falling.

use crate::gpio_i2c::{BASE, SCL, SDA, SIZE};
use crate::i2c_bus::I2cBus;
use crate::i2c_decode::PinDecoder;
use crate::{Device, Region};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// The GPIO window with a simulated I2C bus on its clock and data pins.
pub struct GpioBus {
    pins: PinDecoder,
    latch: [u8; SIZE as usize],
}

impl GpioBus {
    /// A port with `bus` on the pins.
    #[must_use]
    pub fn new(bus: I2cBus) -> Self {
        Self { pins: PinDecoder::new(bus), latch: [0; SIZE as usize] }
    }

    /// The bus (event log, slaves).
    #[must_use]
    pub fn bus(&self) -> &I2cBus {
        self.pins.bus()
    }

    /// The bus, mutably.
    pub fn bus_mut(&mut self) -> &mut I2cBus {
        self.pins.bus_mut()
    }

    fn byte(&self, offset: u32) -> u8 {
        self.latch.get(offset as usize).copied().unwrap_or(0)
    }

    /// The master's level on a line: its output level if the output enable bit is clear, else released high.
    fn line(&self, mask: u8) -> u8 {
        if self.byte(0) & mask == 0 { u8::from(self.byte(4) & mask != 0) } else { 1 }
    }

    fn changed(&mut self) {
        self.pins.update(self.line(SCL), self.line(SDA));
    }
}

impl Region for GpioBus {
    fn size(&self) -> u32 {
        SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        if offset + width.bytes() as u32 > SIZE {
            return Err(EmuError::BadAccess { addr: Addr::new(BASE + offset), width });
        }
        let mut out = 0;
        for i in 0..width.bytes() as u32 {
            let at = offset + i;
            let mut byte = self.byte(at);
            if at == 8 {
                byte = (self.line(SCL) * SCL) | ((self.line(SDA) & self.pins.drive()) * SDA);
            }
            out |= u32::from(byte) << (8 * i);
        }
        Ok(out)
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        let n = width.bytes() as u32;
        if offset + n > SIZE {
            return Err(EmuError::BadAccess { addr: Addr::new(BASE + offset), width });
        }
        for i in 0..n {
            if let Some(b) = self.latch.get_mut((offset + i) as usize) {
                *b = (value >> (8 * i)) as u8;
            }
        }
        if (offset..offset + n).any(|o| o == 0 || o == 4) {
            self.changed();
        }
        Ok(())
    }
}

impl Device for GpioBus {
    fn base(&self) -> Addr {
        Addr::new(BASE)
    }
}
