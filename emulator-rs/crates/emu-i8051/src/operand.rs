//! Operand addressing shared by the instruction groups: the low nibble of most opcodes picks the operand
//! (`4` immediate, `5` direct, `6`/`7` `@R0`/`@R1`, `8..F` `R0..R7`).

use crate::cpu::Cpu8051;

/// A byte location an instruction reads or writes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Loc {
    /// Direct address (internal RAM below 0x80, SFR above).
    Direct(u8),
    /// Internal RAM address (register or indirect access reaches the upper 128 bytes).
    Iram(u8),
}

impl Cpu8051 {
    /// The location named by low nibble `low` (5 and up); `a1` is the direct address for 5.
    pub(crate) fn loc(&self, low: u8, a1: u8) -> Loc {
        match low {
            5 => Loc::Direct(a1),
            6 | 7 => Loc::Iram(self.iram[usize::from(self.reg_at(low & 1))]),
            _ => Loc::Iram(self.reg_at(low & 7)),
        }
    }

    pub(crate) fn load(&mut self, l: Loc) -> u8 {
        match l {
            Loc::Direct(a) => self.direct(a),
            Loc::Iram(a) => self.iram[usize::from(a)],
        }
    }

    pub(crate) fn store(&mut self, l: Loc, v: u8) {
        match l {
            Loc::Direct(a) => self.set_direct(a, v),
            Loc::Iram(a) => {
                self.iram[usize::from(a)] = v;
                self.iram_written[usize::from(a)] = true;
            }
        }
    }

    /// The second operand of the accumulator rows: immediate (`a1`) for low nibble 4, else the location.
    pub(crate) fn source(&mut self, low: u8, a1: u8) -> u8 {
        if low == 4 {
            a1
        } else {
            let l = self.loc(low, a1);
            self.load(l)
        }
    }
}
