//! Boolean group: carry and bit-addressable operations.

use crate::cpu::Cpu8051;

impl Cpu8051 {
    /// Executes a bit opcode; false if `op` is not in this group.
    pub(crate) fn exec_bit(&mut self, op: u8, a1: u8) -> bool {
        match op {
            0x72 | 0xA0 | 0x82 | 0xB0 => {
                let b = self.bit(a1);
                let c = self.cy();
                self.set_cy(match op {
                    0x72 => c || b,
                    0xA0 => c || !b,
                    0x82 => c && b,
                    _ => c && !b,
                });
            }
            0x92 => self.set_bit(a1, self.cy()),
            0xA2 => {
                let b = self.bit(a1);
                self.set_cy(b);
            }
            0xB2 => {
                let b = self.bit(a1);
                self.set_bit(a1, !b);
            }
            0xB3 => self.set_cy(!self.cy()),
            0xC2 => self.set_bit(a1, false),
            0xC3 => self.set_cy(false),
            0xD2 => self.set_bit(a1, true),
            0xD3 => self.set_cy(true),
            _ => return false,
        }
        true
    }
}
