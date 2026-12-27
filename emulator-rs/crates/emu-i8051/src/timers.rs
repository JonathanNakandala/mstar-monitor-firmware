//! Timers 0 and 1 and interrupt delivery: called every 16 instructions.

use crate::cpu::Cpu8051;
use crate::regs::{IE, TCON, TH0, TH1, TL0, TL1, TMOD};

/// (vector, IE bit, TCON flag bit): external 0, timer 0, external 1, timer 1. The serial ports interrupt only when the serial model is on (`serial_api.rs`).
const INTERRUPTS: [(u16, u8, u8); 4] = [(0x03, 0x01, 0x02), (0x0B, 0x02, 0x20), (0x13, 0x04, 0x08), (0x1B, 0x08, 0x80)];

/// Instructions between timer ticks and interrupt checks.
pub(crate) const TICK_EVERY: u64 = 16;

impl Cpu8051 {
    /// Advances both timers by `n` counts. Mode 2 reloads from the high byte; every other mode counts 16 bits.
    pub(crate) fn tick_timers(&mut self, n: u32) {
        for (run, flag, lo, hi, shift) in [(0x10, 0x20, TL0, TH0, 0), (0x40, 0x80, TL1, TH1, 4)] {
            if self.s(TCON) & run == 0 {
                continue;
            }
            let (low, high) = (u32::from(self.s(lo)), u32::from(self.s(hi)));
            if self.s(TMOD) >> shift & 3 == 2 {
                let mut total = low + n;
                if total > 0xFF {
                    self.set_s(TCON, self.s(TCON) | flag);
                    total = high + (total - 0x100) % (0x100 - high);
                }
                self.set_s(lo, total as u8);
            } else {
                let total = (high << 8 | low) + n;
                if total > 0xFFFF {
                    self.set_s(TCON, self.s(TCON) | flag);
                }
                self.set_s(hi, (total >> 8) as u8);
                self.set_s(lo, total as u8);
            }
        }
    }

    /// Delivers the first enabled pending interrupt unless one is in service (single level; `RETI` ends it).
    pub(crate) fn deliver_interrupt(&mut self) {
        self.serial_poll();
        let enable = self.s(IE);
        if self.in_service || enable & 0x80 == 0 {
            return;
        }
        for (vector, bit, flag) in INTERRUPTS {
            if enable & bit != 0 && self.s(TCON) & flag != 0 {
                self.set_s(TCON, self.s(TCON) & !flag);
                self.in_service = true;
                self.call(vector);
                return;
            }
        }
        if let Some(vector) = self.serial_vector() {
            self.in_service = true;
            self.call(vector);
        }
    }
}
