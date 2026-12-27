//! Arithmetic group: INC, DEC, ADD, ADDC, SUBB, MUL, DIV, DA.

use crate::alu::{self, Flags};
use crate::cpu::Cpu8051;
use crate::regs::{AC, B, CY, OV, PSW};

impl Cpu8051 {
    fn set_flags(&mut self, f: Flags) {
        let keep = self.s(PSW) & !(CY | AC | OV);
        let bits = if f.cy { CY } else { 0 } | if f.ac { AC } else { 0 } | if f.ov { OV } else { 0 };
        self.set_s(PSW, keep | bits);
    }

    /// Executes an arithmetic opcode; false if `op` is not in this group.
    pub(crate) fn exec_arith(&mut self, op: u8, a1: u8) -> bool {
        let (high, low) = (op >> 4, op & 0xF);
        match op {
            0x04 => self.set_acc(self.acc().wrapping_add(1)),
            0x14 => self.set_acc(self.acc().wrapping_sub(1)),
            0x05..=0x0F | 0x15..=0x1F => {
                let l = self.loc(low, a1);
                let v = self.load(l);
                self.store(l, if high == 0 { v.wrapping_add(1) } else { v.wrapping_sub(1) });
            }
            0x24..=0x2F | 0x34..=0x3F | 0x94..=0x9F => {
                let v = self.source(low, a1);
                let carry = high != 2 && self.cy();
                let (r, f) = if high == 9 { alu::sub(self.acc(), v, carry) } else { alu::add(self.acc(), v, carry) };
                self.set_flags(f);
                self.set_acc(r);
            }
            0x84 => {
                let (q, r, ov) = alu::div(self.acc(), self.s(B));
                self.set_cy(false);
                self.set_acc(q);
                self.set_s(B, r);
                self.set_ov(ov);
            }
            0xA4 => {
                let (lo, hi, ov) = alu::mul(self.acc(), self.s(B));
                self.set_acc(lo);
                self.set_s(B, hi);
                self.set_cy(false);
                self.set_ov(ov);
            }
            0xD4 => {
                let (a, cy) = alu::da(self.acc(), self.cy(), self.s(PSW) & AC != 0);
                self.set_cy(cy);
                self.set_acc(a);
            }
            _ => return false,
        }
        true
    }
}
