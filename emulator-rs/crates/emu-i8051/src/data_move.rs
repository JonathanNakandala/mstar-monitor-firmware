//! Data-transfer group: MOV, MOVX, MOVC, PUSH, POP, XCH, XCHD, INC DPTR.

use crate::cpu::Cpu8051;
use crate::operand::Loc;
use crate::regs::P2;
use emu_core::EmuResult;

impl Cpu8051 {
    fn movx_addr(&self, op: u8) -> u16 {
        u16::from(self.s(P2)) << 8 | u16::from(self.iram[usize::from(self.reg_at(op & 1))])
    }

    /// Executes a data-move opcode; `Ok(false)` if `op` is not in this group.
    pub(crate) fn exec_move(&mut self, op: u8, a1: u8, a2: u8) -> bool {
        let low = op & 0xF;
        match op {
            0x74 => self.set_acc(a1),
            0x75 => self.set_direct(a1, a2),
            0x76..=0x7F => {
                let l = self.loc(low, a1);
                self.store(l, a1);
            }
            0xE5..=0xEF => {
                let l = self.loc(low, a1);
                let v = self.load(l);
                self.set_acc(v);
            }
            0xF5..=0xFF => {
                let l = self.loc(low, a1);
                self.store(l, self.acc());
            }
            0x85 => {
                let v = self.direct(a1);
                self.set_direct(a2, v);
            }
            0x86..=0x8F => {
                let l = self.loc(low, a1);
                let v = self.load(l);
                self.set_direct(a1, v);
            }
            0xA6..=0xAF => {
                let v = self.direct(a1);
                let l = self.loc(low, a1);
                self.store(l, v);
            }
            0x90 => self.set_dptr(u16::from(a1) << 8 | u16::from(a2)),
            0xA3 => self.set_dptr(self.dptr().wrapping_add(1)),
            0xC0 => {
                let v = self.direct(a1);
                self.push(v);
            }
            0xD0 => {
                let v = self.pop();
                self.set_direct(a1, v);
            }
            0xC5..=0xCF => self.exchange(low, a1),
            0xD6 | 0xD7 => {
                let l = self.loc(low, a1);
                let (a, v) = (self.acc(), self.load(l));
                self.set_acc(a & 0xF0 | v & 0x0F);
                self.store(l, v & 0xF0 | a & 0x0F);
            }
            _ => return false,
        }
        true
    }

    /// MOVX and MOVC; `Ok(false)` if `op` is not one of them.
    pub(crate) fn exec_external(&mut self, op: u8) -> EmuResult<bool> {
        match op {
            0xE0 | 0xE2 | 0xE3 => {
                let addr = if op == 0xE0 { self.dptr() } else { self.movx_addr(op) };
                let v = self.x_read(addr)?;
                self.set_acc(v);
            }
            0xF0 | 0xF2 | 0xF3 => {
                let addr = if op == 0xF0 { self.dptr() } else { self.movx_addr(op) };
                self.x_write(addr, self.acc())?;
            }
            0x83 => self.set_acc(self.code.byte(usize::from(self.pc.wrapping_add(u16::from(self.acc()))))),
            0x93 => self.set_acc(self.code.byte(usize::from(self.dptr().wrapping_add(u16::from(self.acc()))))),
            _ => return Ok(false),
        }
        Ok(true)
    }

    /// XCH A,x (0xC5..0xCF); 0xC4 (SWAP) is in the logic group.
    fn exchange(&mut self, low: u8, a1: u8) {
        let l: Loc = self.loc(low, a1);
        let old = self.load(l);
        self.store(l, self.acc());
        self.set_acc(old);
    }
}
