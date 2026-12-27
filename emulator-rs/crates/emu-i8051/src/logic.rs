//! Logic group: ANL, ORL, XRL, CLR A, CPL A, SWAP, RL, RLC, RR, RRC.

use crate::cpu::Cpu8051;

fn apply(high: u8, a: u8, b: u8) -> u8 {
    match high {
        4 => a | b,
        5 => a & b,
        _ => a ^ b,
    }
}

impl Cpu8051 {
    /// Executes a logic opcode; false if `op` is not in this group.
    pub(crate) fn exec_logic(&mut self, op: u8, a1: u8, a2: u8) -> bool {
        let (high, low) = (op >> 4, op & 0xF);
        match op {
            0x44..=0x4F | 0x54..=0x5F | 0x64..=0x6F => {
                let v = self.source(low, a1);
                self.set_acc(apply(high, self.acc(), v));
            }
            0x42 | 0x52 | 0x62 | 0x43 | 0x53 | 0x63 => {
                let value = if low == 2 { self.acc() } else { a2 };
                let old = self.direct(a1);
                self.set_direct(a1, apply(high, old, value));
            }
            0xE4 => self.set_acc(0),
            0xF4 => self.set_acc(!self.acc()),
            0xC4 => self.set_acc(self.acc().rotate_left(4)),
            0x03 => self.set_acc(self.acc().rotate_right(1)),
            0x23 => self.set_acc(self.acc().rotate_left(1)),
            0x13 => {
                let a = self.acc();
                self.set_acc(a >> 1 | u8::from(self.cy()) << 7);
                self.set_cy(a & 1 != 0);
            }
            0x33 => {
                let a = self.acc();
                self.set_acc(a << 1 | u8::from(self.cy()));
                self.set_cy(a & 0x80 != 0);
            }
            _ => return false,
        }
        true
    }
}
