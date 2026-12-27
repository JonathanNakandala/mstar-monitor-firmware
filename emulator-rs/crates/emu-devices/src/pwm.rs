//! PWM channels: period, duty, divider and an enable/invert control per channel, with readback and host-visible
//! state. [U] The register layout is the emulator's own: the KTC/GP27U application has the string " out of PWM CH "
//! but no code reaching a PWM register block was pinned; the Dell PM drives
//! its standby LED through PM XDATA 0x0591, which is the PM side and not modelled here.
//!
//! Per channel, `0x10` bytes from the base: `+0x00` PERIOD (16 bit), `+0x04` DUTY (16 bit), `+0x08` CTRL (ENABLE=1,
//! INVERT=2), `+0x0C` DIV (16 bit). Reads return what was written (masked to the register width); nothing is derived
//! from time, the host reads the state through [`Pwm::channel`].

use crate::codec::{Reader, Writer};
use crate::{Device, Region};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// Default CPU address [U].
pub const BASE: u32 = 0xA0F0_1000;
/// Channels in the default device.
pub const CHANNELS: usize = 8;
const STRIDE: u32 = 0x10;

/// CTRL bits.
pub mod ctrl {
    /// The channel outputs.
    pub const ENABLE: u32 = 1;
    /// The output is inverted.
    pub const INVERT: u32 = 2;
}

/// One channel as the host sees it.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct PwmChannel {
    /// Period in counter ticks.
    pub period: u32,
    /// High time in ticks.
    pub duty: u32,
    /// Control bits ([`ctrl`]).
    pub ctrl: u32,
    /// Clock divider.
    pub div: u32,
}

impl PwmChannel {
    /// True if enabled.
    #[must_use]
    pub fn enabled(&self) -> bool {
        self.ctrl & ctrl::ENABLE != 0
    }

    /// Output duty cycle in 0.0..=1.0 (0 for a disabled channel or a zero period; duty above period clamps to 1;
    /// inversion applied).
    #[must_use]
    pub fn duty_fraction(&self) -> f64 {
        if !self.enabled() || self.period == 0 {
            return 0.0;
        }
        let f = f64::from(self.duty.min(self.period)) / f64::from(self.period);
        if self.ctrl & ctrl::INVERT != 0 { 1.0 - f } else { f }
    }
}

/// The PWM block.
#[derive(Clone, Debug)]
pub struct Pwm {
    base: u32,
    channels: Vec<PwmChannel>,
}

impl Pwm {
    /// `n` channels at `base`.
    #[must_use]
    pub fn new(base: u32, n: usize) -> Self {
        Self { base, channels: vec![PwmChannel::default(); n] }
    }

    /// Channel `i`, if it exists.
    #[must_use]
    pub fn channel(&self, i: usize) -> Option<PwmChannel> {
        self.channels.get(i).copied()
    }
}

impl Default for Pwm {
    fn default() -> Self {
        Self::new(BASE, CHANNELS)
    }
}

fn field(c: &mut PwmChannel, reg: u32) -> Option<(&mut u32, u32)> {
    match reg {
        0 => Some((&mut c.period, 0xFFFF)),
        4 => Some((&mut c.duty, 0xFFFF)),
        8 => Some((&mut c.ctrl, 3)),
        0xC => Some((&mut c.div, 0xFFFF)),
        _ => None,
    }
}

impl Region for Pwm {
    fn size(&self) -> u32 {
        self.channels.len() as u32 * STRIDE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        let n = width.bytes() as u32;
        if offset + n > self.size() {
            return Err(EmuError::BadAccess { addr: Addr::new(self.base + offset), width });
        }
        let (ch, reg) = ((offset / STRIDE) as usize, (offset % STRIDE) & !3);
        let word = self.channels.get_mut(ch).and_then(|c| field(c, reg)).map_or(0, |(v, _)| *v);
        let mask = if n >= 4 { u32::MAX } else { (1 << (8 * n)) - 1 };
        Ok((word >> (8 * (offset & 3))) & mask)
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        let n = width.bytes() as u32;
        if offset + n > self.size() {
            return Err(EmuError::BadAccess { addr: Addr::new(self.base + offset), width });
        }
        let (ch, reg) = ((offset / STRIDE) as usize, (offset % STRIDE) & !3);
        let shift = 8 * (offset & 3);
        let mask = if n >= 4 { u32::MAX } else { ((1u32 << (8 * n)) - 1) << shift };
        if let Some((slot, limit)) = self.channels.get_mut(ch).and_then(|c| field(c, reg)) {
            *slot = ((*slot & !mask) | ((value << shift) & mask)) & limit;
        }
        Ok(())
    }
}

impl Device for Pwm {
    fn base(&self) -> Addr {
        Addr::new(self.base)
    }

    fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        w.u32(self.channels.len() as u32);
        for c in &self.channels {
            w.u32(c.period).u32(c.duty).u32(c.ctrl).u32(c.div);
        }
        w.finish()
    }

    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(data);
        if r.u32()? as usize != self.channels.len() {
            return Err(EmuError::InvalidImage("pwm snapshot: channel count".into()));
        }
        let mut next = Vec::with_capacity(self.channels.len());
        for _ in 0..self.channels.len() {
            next.push(PwmChannel { period: r.u32()?, duty: r.u32()?, ctrl: r.u32()?, div: r.u32()? });
        }
        r.done()?;
        self.channels = next;
        Ok(())
    }
}
