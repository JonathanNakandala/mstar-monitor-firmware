//! Control-flow group: AJMP, ACALL, LJMP, LCALL, RET, RETI, SJMP, JMP @A+DPTR, conditional jumps, CJNE, DJNZ, NOP.

use crate::cpu::Cpu8051;

impl Cpu8051 {
    /// Executes a branch opcode (`self.pc` already points past it); false if `op` is not in this group.
    pub(crate) fn exec_branch(&mut self, op: u8, a1: u8, a2: u8) -> bool {
        let low = op & 0xF;
        if low == 1 {
            let target = self.pc & 0xF800 | u16::from(op >> 5) << 8 | u16::from(a1);
            if op & 0x10 != 0 {
                self.call(target);
            } else {
                self.pc = target;
            }
            return true;
        }
        match op {
            0x00 => {}
            0x02 => self.pc = u16::from(a1) << 8 | u16::from(a2),
            0x12 => self.call(u16::from(a1) << 8 | u16::from(a2)),
            0x22 | 0x32 => {
                let hi = self.pop();
                self.pc = u16::from(hi) << 8 | u16::from(self.pop());
                if op == 0x32 {
                    self.in_service = false;
                }
            }
            0x73 => self.pc = u16::from(self.acc()).wrapping_add(self.dptr()),
            0x80 => self.pc = self.rel(a1),
            0x40 => self.jump_if(self.cy(), a1),
            0x50 => self.jump_if(!self.cy(), a1),
            0x60 => self.jump_if(self.acc() == 0, a1),
            0x70 => self.jump_if(self.acc() != 0, a1),
            0x10 => {
                if self.bit(a1) {
                    self.set_bit(a1, false);
                    self.pc = self.rel(a2);
                }
            }
            0x20 | 0x30 => {
                if self.bit(a1) == (op == 0x20) {
                    self.pc = self.rel(a2);
                }
            }
            0xB4..=0xBF => {
                let (left, right) = match op {
                    0xB4 => (self.acc(), a1),
                    0xB5 => (self.acc(), self.direct(a1)),
                    _ => {
                        let l = self.loc(op & 0xF, a1);
                        (self.load(l), a1)
                    }
                };
                self.set_cy(left < right);
                self.jump_if(left != right, a2);
            }
            0xD5 | 0xD8..=0xDF => {
                let (l, offset) = if op == 0xD5 { (self.loc(5, a1), a2) } else { (self.loc(low, a1), a1) };
                let v = self.load(l).wrapping_sub(1);
                self.store(l, v);
                self.jump_if(v != 0, offset);
            }
            _ => return false,
        }
        true
    }

    fn jump_if(&mut self, cond: bool, offset: u8) {
        if cond {
            self.pc = self.rel(offset);
        }
    }
}
