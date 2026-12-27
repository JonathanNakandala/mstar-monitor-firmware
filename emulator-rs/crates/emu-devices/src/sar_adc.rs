//! The AP-side SAR ADC: configurable per-channel 10-bit values. The layout follows the Dell application's ADC read
//!: ADC slot `s` is a 16-bit result at `base + 4*s` (`0xA0007440 +
//! 4*s`, the doc's register `0x3A20 + 2*s` at two bytes per register index [C]); channels above 5 read slot `ch + 2`
//! (channels 8 and 9, the cable detect inputs, are slots 10 and 11 at `0x3A34`/`0x3A36`) [C]; the function sets bit 4 of
//! the byte at `base + 0x8D` (register `0x3A67`, read-modify-write) before sampling [C]; what that bit does in hardware
//! is [U], it reads back as written here and sampling needs nothing else. The button ladder `0x3A20..0x3A26` is the PM
//! side and not modelled here.

use crate::codec::{Reader, Writer};
use crate::{Device, Region};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// Default CPU address: slot 0 at the register `0x3A20`.
pub const BASE: u32 = 0xA000_7440;
/// ADC slots.
pub const SLOTS: usize = 16;
/// Full-scale value (10 bit).
pub const MAX: u16 = 0x3FF;
/// Byte offset of the control byte (register `0x3A67`).
pub const CTRL: u32 = 0x8D;
const SIZE: u32 = 0x90;

/// The slot a channel number reads (channels above 5 are shifted by 2).
#[must_use]
pub fn slot_of(channel: usize) -> usize {
    if channel > 5 { channel + 2 } else { channel }
}

/// The ADC.
#[derive(Clone, Debug)]
pub struct SarAdc {
    base: u32,
    values: [u16; SLOTS],
    ctrl: u8,
    /// Result reads served, for tests.
    pub samples: u64,
}

impl SarAdc {
    /// An ADC at `base`, all slots reading 0.
    #[must_use]
    pub fn new(base: u32) -> Self {
        Self { base, values: [0; SLOTS], ctrl: 0, samples: 0 }
    }

    /// Sets what ADC channel `ch` reads (clamped to 10 bits); false if the channel's slot does not exist.
    pub fn set_channel(&mut self, ch: usize, value: u16) -> bool {
        self.set_slot(slot_of(ch), value)
    }

    /// Sets what slot `slot` reads (clamped to 10 bits); false if there is no such slot.
    pub fn set_slot(&mut self, slot: usize, value: u16) -> bool {
        self.values.get_mut(slot).map(|v| *v = value.min(MAX)).is_some()
    }

    /// The control byte as the firmware left it.
    #[must_use]
    pub fn ctrl(&self) -> u8 {
        self.ctrl
    }

    fn byte(&mut self, at: u32) -> u8 {
        if at == CTRL {
            return self.ctrl;
        }
        let (slot, part) = ((at / 4) as usize, at % 4);
        if part == 0 {
            self.samples += 1;
        }
        let v = self.values.get(slot).copied().unwrap_or(0);
        if part < 2 && at < SLOTS as u32 * 4 { v.to_le_bytes().get(part as usize).copied().unwrap_or(0) } else { 0 }
    }
}

impl Default for SarAdc {
    fn default() -> Self {
        Self::new(BASE)
    }
}

impl Region for SarAdc {
    fn size(&self) -> u32 {
        SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        if offset + width.bytes() as u32 > SIZE {
            return Err(EmuError::BadAccess { addr: Addr::new(self.base + offset), width });
        }
        Ok((0..width.bytes() as u32).fold(0, |acc, i| acc | u32::from(self.byte(offset + i)) << (8 * i)))
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        if offset + width.bytes() as u32 > SIZE {
            return Err(EmuError::BadAccess { addr: Addr::new(self.base + offset), width });
        }
        if (offset..offset + width.bytes() as u32).contains(&CTRL) {
            self.ctrl = (value >> (8 * (CTRL - offset))) as u8;
        }
        Ok(())
    }
}

impl Device for SarAdc {
    fn base(&self) -> Addr {
        Addr::new(self.base)
    }

    fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        self.values.iter().for_each(|v| {
            w.u32(u32::from(*v));
        });
        w.u8(self.ctrl);
        w.finish()
    }

    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(data);
        let mut values = [0u16; SLOTS];
        for v in &mut values {
            *v = r.u32()? as u16;
        }
        let ctrl = r.u8()?;
        r.done()?;
        (self.values, self.ctrl) = (values, ctrl);
        Ok(())
    }
}
