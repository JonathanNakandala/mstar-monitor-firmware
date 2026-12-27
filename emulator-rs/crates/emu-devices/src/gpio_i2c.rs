//! The GPIO bytes the firmware bit-bangs the EEPROM with: 0xA0000840 output enable, +4 output level, +8 input
//! level; clock on bit 4, data on bit 5. Everything else in the 12-byte window is a latch. Port of
//! the reference emulator's `eeprom` [C: boot code]. A cleared output-enable bit means "output enabled" and the
//! level register is what is driven; a set bit releases the line (pull-up) [I].

use crate::eeprom::I2cEeprom;
use crate::{Device, Region};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// CPU address of the output-enable byte.
pub const BASE: u32 = 0xA000_0840;
const OEN: u32 = 0;
const OUT: u32 = 4;
const IN: u32 = 8;
/// Window size.
pub const SIZE: u32 = 12;
/// Clock bit.
pub const SCL: u8 = 0x10;
/// Data bit.
pub const SDA: u8 = 0x20;

/// The port with its slave.
#[derive(Clone, Debug, Default)]
pub struct GpioI2c {
    slave: I2cEeprom,
    latch: [u8; SIZE as usize],
    drive: u8,
}

impl GpioI2c {
    /// A port with `slave` on the bus.
    #[must_use]
    pub fn new(slave: I2cEeprom) -> Self {
        Self { slave, latch: [0; SIZE as usize], drive: 1 }
    }

    /// The EEPROM.
    #[must_use]
    pub fn slave(&self) -> &I2cEeprom {
        &self.slave
    }

    /// The EEPROM, mutably.
    pub fn slave_mut(&mut self) -> &mut I2cEeprom {
        &mut self.slave
    }

    fn byte(&self, offset: u32) -> u8 {
        self.latch.get(offset as usize).copied().unwrap_or(0)
    }

    /// The byte the firmware last wrote at `offset` of the window (the HDMI bank-select bits live in byte 0 [I]).
    #[must_use]
    pub fn latch(&self, offset: u32) -> u8 {
        self.byte(offset)
    }

    /// The master's contribution on a line: its level if its output is enabled (oen bit clear), else released high.
    fn line(&self, mask: u8) -> u8 {
        if self.byte(OEN) & mask == 0 { u8::from(self.byte(OUT) & mask != 0) } else { 1 }
    }

    fn changed(&mut self) {
        self.drive = self.slave.update(self.line(SCL), self.line(SDA));
    }
}

impl Region for GpioI2c {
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
            if at == IN {
                let sda = self.line(SDA) & self.drive;
                byte = (self.line(SCL) * SCL) | (sda * SDA);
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
        if (offset..offset + n).contains(&OUT) || (offset..offset + n).contains(&OEN) {
            self.changed();
        }
        Ok(())
    }
}

impl Device for GpioI2c {
    fn base(&self) -> Addr {
        Addr::new(BASE)
    }

    fn snapshot(&self) -> Vec<u8> {
        let mut v = self.latch.to_vec();
        v.push(self.drive);
        v.extend(self.slave.snapshot());
        v
    }

    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let (head, slave) = data
            .split_at_checked(SIZE as usize + 1)
            .ok_or_else(|| EmuError::InvalidImage("gpio snapshot truncated".into()))?;
        let (drive, latch) = head.split_last().ok_or_else(|| EmuError::InvalidImage("gpio snapshot empty".into()))?;
        let mut next = self.slave.clone();
        next.restore(slave)?;
        self.latch.copy_from_slice(latch);
        (self.drive, self.slave) = (*drive, next);
        Ok(())
    }
}
