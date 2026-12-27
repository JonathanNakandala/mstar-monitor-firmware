//! SFR numbers, direct and bit addressing, the register bank, stack and the accumulator-side helpers.

use crate::cpu::Cpu8051;

/// Accumulator.
pub const ACC: u8 = 0xE0;
/// B register.
pub const B: u8 = 0xF0;
/// Program status word.
pub const PSW: u8 = 0xD0;
/// Stack pointer.
pub const SP: u8 = 0x81;
/// Data pointer low byte.
pub const DPL: u8 = 0x82;
/// Data pointer high byte.
pub const DPH: u8 = 0x83;
/// Port 2 (the high address byte of `MOVX @Ri`).
pub const P2: u8 = 0xA0;
/// Interrupt enable.
pub const IE: u8 = 0xA8;
/// Timer control.
pub const TCON: u8 = 0x88;
/// Timer mode.
pub const TMOD: u8 = 0x89;
/// Timer 0 low byte.
pub const TL0: u8 = 0x8A;
/// Timer 1 low byte.
pub const TL1: u8 = 0x8B;
/// Timer 0 high byte.
pub const TH0: u8 = 0x8C;
/// Timer 1 high byte.
pub const TH1: u8 = 0x8D;

pub(crate) const CY: u8 = 0x80;
pub(crate) const AC: u8 = 0x40;
pub(crate) const OV: u8 = 0x04;

impl Cpu8051 {
    #[inline]
    pub(crate) fn s(&self, sfr: u8) -> u8 {
        self.sfr[usize::from(sfr & 0x7F)]
    }

    #[inline]
    pub(crate) fn set_s(&mut self, sfr: u8, v: u8) {
        self.sfr[usize::from(sfr & 0x7F)] = v;
    }

    /// Direct addressing: internal RAM below 0x80, an SFR at and above.
    pub(crate) fn direct(&mut self, a: u8) -> u8 {
        if a < 0x80 {
            return self.iram[usize::from(a)];
        }
        if let Some(ser) = self.serial.as_mut()
            && let Some((port, data)) = ser.decode(a)
        {
            return ser.read(port, data, self.icount, &mut self.sfr);
        }
        let stored = if a == PSW && self.hardware_parity {
            (self.s(PSW) & 0xFE) | (self.s(ACC).count_ones() as u8 & 1)
        } else {
            self.s(a)
        };
        match self.sfr_device.as_mut() {
            Some(d) => d.read(a, stored),
            None => stored,
        }
    }

    pub(crate) fn set_direct(&mut self, a: u8, v: u8) {
        if a < 0x80 {
            self.iram[usize::from(a)] = v;
            self.iram_written[usize::from(a)] = true;
        } else {
            if let Some(ser) = self.serial.as_mut()
                && let Some((port, data)) = ser.decode(a)
            {
                ser.write(port, data, v, self.icount, &mut self.sfr);
            }
            if let Some(ser) = self.serial.as_mut()
                && ser.is_baud_reg(a)
            {
                ser.rebaud(crate::serial::Port::Uart1, a, v, self.icount, &mut self.sfr);
            }
            self.set_s(a, v);
            if let Some(d) = self.sfr_device.as_mut() {
                d.write(a, v);
            }
        }
    }

    fn bit_byte(n: u8) -> u8 {
        if n < 0x80 { 0x20 + (n >> 3) } else { n & 0xF8 }
    }

    pub(crate) fn bit(&mut self, n: u8) -> bool {
        self.direct(Self::bit_byte(n)) >> (n & 7) & 1 != 0
    }

    pub(crate) fn set_bit(&mut self, n: u8, v: bool) {
        let byte = Self::bit_byte(n);
        let old = self.direct(byte);
        let mask = 1 << (n & 7);
        self.set_direct(byte, if v { old | mask } else { old & !mask });
    }

    /// Internal RAM address of register `Rn` in the current bank.
    #[inline]
    pub(crate) fn reg_at(&self, n: u8) -> u8 {
        (self.s(PSW) & 0x18) + n
    }

    #[inline]
    pub(crate) fn acc(&self) -> u8 {
        self.s(ACC)
    }

    #[inline]
    pub(crate) fn set_acc(&mut self, v: u8) {
        self.set_s(ACC, v);
    }

    #[inline]
    pub(crate) fn cy(&self) -> bool {
        self.s(PSW) & CY != 0
    }

    pub(crate) fn set_cy(&mut self, on: bool) {
        let p = self.s(PSW) & !CY;
        self.set_s(PSW, if on { p | CY } else { p });
    }

    pub(crate) fn set_ov(&mut self, on: bool) {
        let p = self.s(PSW) & !OV;
        self.set_s(PSW, if on { p | OV } else { p });
    }

    pub(crate) fn dptr(&self) -> u16 {
        u16::from(self.s(DPH)) << 8 | u16::from(self.s(DPL))
    }

    pub(crate) fn set_dptr(&mut self, v: u16) {
        self.set_s(DPH, (v >> 8) as u8);
        self.set_s(DPL, v as u8);
    }

    pub(crate) fn push(&mut self, v: u8) {
        let sp = self.s(SP).wrapping_add(1);
        self.set_s(SP, sp);
        self.iram[usize::from(sp)] = v;
        self.iram_written[usize::from(sp)] = true;
    }

    pub(crate) fn pop(&mut self) -> u8 {
        let sp = self.s(SP);
        self.set_s(SP, sp.wrapping_sub(1));
        self.iram[usize::from(sp)]
    }

    pub(crate) fn call(&mut self, target: u16) {
        self.push(self.pc as u8);
        self.push((self.pc >> 8) as u8);
        self.pc = target;
    }

    /// Target of a relative jump from the already advanced `pc`.
    pub(crate) fn rel(&self, offset: u8) -> u16 {
        self.pc.wrapping_add(i16::from(offset as i8) as u16)
    }
}
