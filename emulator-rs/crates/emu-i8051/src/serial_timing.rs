//! Frame timing of the two UARTs: bit time in oscillator clocks from the mode and the baud source.
//!
//! UART 0:
//! mode 0 shifts at fosc/12; mode 2 at fosc/64 (fosc/32 with `PCON.SMOD`); modes 1 and 3 from timer 1 in mode 2
//! (`TH1`, `TMOD.5`) or, when `ADCON0.7` (`BD`, SFR 0xD8) is set, from the 10-bit reload `S0RELH:S0RELL`
//! (0xBA:0xAA) as fosc*2^SMOD/(64*(1024-reload)). UART 1: fosc/(32*(1024-reload)) with `S1RELH:S1RELL` (0xBB:0x9D).
//! The formulas are the C517A data-sheet ones [I]; the registers and their use are in the firmware [C].

use crate::serial::Port;

pub(crate) const SCON: u8 = 0x98;
pub(crate) const SBUF: u8 = 0x99;
pub(crate) const S1CON: u8 = 0x9B;
pub(crate) const S1BUF: u8 = 0x9C;
const PCON: u8 = 0x87;
const ADCON0: u8 = 0xD8;
const TMOD: u8 = 0x89;
const TH1: u8 = 0x8D;
const TL1: u8 = 0x8B;

/// What a frame costs for the settings in force at its start.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Frame {
    /// Bits in the frame including start and stop.
    pub(crate) bits: u64,
    /// Oscillator clocks per bit.
    pub(crate) bit_clocks: u64,
    /// `TI` is raised after the last data bit in mode 0, at the start of the stop bit otherwise.
    pub(crate) sync: bool,
}

fn reg(sfr: &[u8; 128], a: u8) -> u64 {
    u64::from(sfr[usize::from(a & 0x7F)])
}

pub(crate) fn frame(port: Port, sfr: &[u8; 128]) -> Frame {
    match port {
        Port::Uart0 => {
            let mode = reg(sfr, SCON) >> 6;
            let smod = reg(sfr, PCON) >> 7 & 1;
            let (bits, bit_clocks) = match mode {
                0 => (8, 12),
                2 => (11, 64 >> smod),
                _ => {
                    let bits = if mode == 1 { 10 } else { 11 };
                    let period = if reg(sfr, ADCON0) & 0x80 != 0 {
                        let rel = (reg(sfr, 0xBA) & 3) << 8 | reg(sfr, 0xAA);
                        (64 * (1024 - rel)) >> smod
                    } else if reg(sfr, TMOD) >> 4 & 3 == 2 {
                        (12 * 32 * (256 - reg(sfr, TH1))) >> smod
                    } else {
                        ((12 * 32 * (0x1_0000 - (reg(sfr, TH1) << 8 | reg(sfr, TL1)))) >> 8) >> smod
                    };
                    (bits, period)
                }
            };
            Frame { bits, bit_clocks: bit_clocks.max(1), sync: mode == 0 }
        }
        Port::Uart1 => {
            let rel = (reg(sfr, 0xBB) & 3) << 8 | reg(sfr, 0x9D);
            let bits = if reg(sfr, S1CON) & 0x80 != 0 { 10 } else { 11 };
            Frame { bits, bit_clocks: 32 * (1024 - rel), sync: false }
        }
    }
}

impl Frame {
    fn instr(clocks: u64, per: u64) -> u64 {
        clocks.div_ceil(per.max(1))
    }

    /// Instructions the line is busy (next frame may start).
    pub(crate) fn busy(self, per: u64) -> u64 {
        Self::instr(self.bits * self.bit_clocks, per).max(1)
    }

    /// Instructions until `TI`.
    pub(crate) fn ti(self, per: u64) -> u64 {
        let bits = if self.sync { self.bits } else { self.bits - 1 };
        Self::instr(bits * self.bit_clocks, per).max(1)
    }

    /// Instructions until `RI` (middle of the stop bit outside mode 0).
    pub(crate) fn ri(self, per: u64) -> u64 {
        let clocks =
            if self.sync { self.bits * self.bit_clocks } else { self.bits * self.bit_clocks - self.bit_clocks / 2 };
        Self::instr(clocks, per).max(1)
    }
}
