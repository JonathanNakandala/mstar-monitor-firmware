//! Jumps and branches. No delay slot [C]. `jal`/`jalr` write the address of the next instruction to r9; the
//! target of `jalr` is read before r9 is written.

use super::Flow;
use super::cmp::holds;
use crate::Cpu;
use emu_aeon_decode::{BranchInsn, Enc};

const LINK: usize = 9;

fn link(cpu: &mut Cpu, pc: u32, len: u32) {
    if let Some(r9) = cpu.r.get_mut(LINK) {
        *r9 = pc.wrapping_add(len);
    }
}

fn go(taken: bool, target: u32) -> Flow {
    if taken { Flow::Jump(target) } else { Flow::Next }
}

/// The values of the two register fields of a 32-bit `0x35` branch (`bg.bles` family), bits 21..25 and 16..20 of the
/// big-endian word.
fn pair(cpu: &Cpu, raw: u32) -> (u32, u32) {
    let at = |n: u32| cpu.r.get((n & 31) as usize).copied().unwrap_or(0);
    (at(raw >> 21), at(raw >> 16))
}

/// Executes a `Branch` instruction. `len` is its length in bytes, `raw` its bytes as a big-endian word (left aligned).
pub(crate) fn exec(cpu: &mut Cpu, insn: &BranchInsn, pc: u32, len: u32, raw: u32) -> Flow {
    match insn {
        BranchInsn::Jump { link: l, target, .. } => {
            if *l {
                link(cpu, pc, len);
            }
            Flow::Jump(*target)
        }
        BranchInsn::JumpReg { link: l, ra, .. } => {
            let target = cpu.reg(*ra);
            if *l {
                link(cpu, pc, len);
            }
            Flow::Jump(target)
        }
        // The Python SLEIGH module reads opcode 0x35 low bits 111 as `b111 rD,rA`: branch if rD == rA, where the vendor
        // table says `bg.bnf` (branch if F clear) [C]. Default = vendor; the switch off = Python.
        // The SLEIGH offset is the 13 bits at 3..15 (the vendor's 23 bits overlap rD and rA), in bytes.
        BranchInsn::Flag { enc: Enc::Long, set: false, .. } if !cpu.quirks.bg_bnf_is_vendor => {
            let (d, a) = pair(cpu, raw);
            let offset = (((raw >> 3) & 0x1fff) as i32) << 19 >> 19;
            go(d == a, pc.wrapping_add(offset as u32))
        }
        // `bg.bf` (low bits 011): the decoder follows the vendor 23 bits; the switch gives the SLEIGH module's 13 [U which].
        BranchInsn::Flag { enc: Enc::Long, set: true, .. } if cpu.quirks.bg_bf_is_13_bit => {
            let offset = (((raw >> 3) & 0x1fff) as i32) << 19 >> 19;
            go(cpu.flag(), pc.wrapping_add(offset as u32))
        }
        BranchInsn::Flag { set, target, .. } => go(cpu.flag() == *set, *target),
        BranchInsn::CondRr { cond, ra, rb, target, .. } => go(holds(*cond, cpu.reg(*ra), cpu.reg(*rb)), *target),
        BranchInsn::CondRi { cond, ra, imm, target, .. } => go(holds(*cond, cpu.reg(*ra), *imm as u32), *target),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_aeon_decode::Cond;
    use emu_core::Reg;

    fn r(n: u8) -> Reg {
        Reg::new(n).unwrap()
    }

    #[test]
    fn jal_links_the_next_instruction_and_jalr_reads_its_target_first() {
        let mut c = Cpu::new();
        let jal = BranchInsn::Jump { enc: Enc::Long, link: true, target: 0x4000 };
        assert_eq!(exec(&mut c, &jal, 0x1000, 4, 0), Flow::Jump(0x4000));
        assert_eq!(c.r[9], 0x1004);
        c.r[9] = 0x7000;
        let jalr = BranchInsn::JumpReg { enc: Enc::Short, link: true, ra: r(9) };
        assert_eq!(exec(&mut c, &jalr, 0x2000, 2, 0), Flow::Jump(0x7000));
        assert_eq!(c.r[9], 0x2002);
        let jr = BranchInsn::JumpReg { enc: Enc::Short, link: false, ra: r(9) };
        assert_eq!(exec(&mut c, &jr, 0x3000, 2, 0), Flow::Jump(0x2002));
    }

    #[test]
    fn conditional_branches_follow_the_flag_and_the_comparison() {
        let mut c = Cpu::new();
        let bf = |set| BranchInsn::Flag { enc: Enc::Medium, set, target: 0x50 };
        assert_eq!(exec(&mut c, &bf(true), 0, 3, 0), Flow::Next);
        assert_eq!(exec(&mut c, &bf(false), 0, 3, 0), Flow::Jump(0x50));
        c.f[crate::flags::F] = 1;
        assert_eq!(exec(&mut c, &bf(true), 0, 3, 0), Flow::Jump(0x50));
        (c.r[1], c.r[2]) = (u32::MAX, 1);
        let rr = |cond| BranchInsn::CondRr { enc: Enc::Long, cond, ra: r(1), rb: r(2), target: 0x60 };
        assert_eq!(exec(&mut c, &rr(Cond::Les), 0, 4, 0), Flow::Jump(0x60));
        assert_eq!(exec(&mut c, &rr(Cond::Leu), 0, 4, 0), Flow::Next);
        let ri = |cond, imm| BranchInsn::CondRi { enc: Enc::Long, cond, ra: r(1), imm, target: 0x70 };
        assert_eq!(exec(&mut c, &ri(Cond::Eq, -1), 0, 4, 0), Flow::Jump(0x70));
        assert_eq!(exec(&mut c, &ri(Cond::Gtu, -2), 0, 4, 0), Flow::Jump(0x70), "unsigned against the 32-bit pattern");
    }

    #[test]
    fn the_python_bnf_quirk_branches_on_equal_registers_only_when_the_vendor_switch_is_off() {
        let mut c = Cpu::new();
        c.quirks.bg_bnf_is_vendor = false; // Earlier work made the vendor reading the default
        let bnf = BranchInsn::Flag { enc: Enc::Long, set: false, target: 0xdead };
        // rD = r3, rA = r3 (fields 21..25 and 16..20), offset field 0x10 at bit 3
        let raw = 0xd400_0000 | 3 << 21 | 3 << 16 | 0x10 << 3 | 0b111;
        assert_eq!(exec(&mut c, &bnf, 0x1000, 4, raw), Flow::Jump(0x1010));
        let raw = raw & !(0x1f << 16) | 4 << 16;
        (c.r[3], c.r[4]) = (1, 2);
        assert_eq!(exec(&mut c, &bnf, 0x1000, 4, raw), Flow::Next);
        c.quirks.bg_bnf_is_vendor = true;
        assert_eq!(exec(&mut c, &bnf, 0x1000, 4, raw), Flow::Jump(0xdead), "F is clear: vendor bnf branches");
    }
}
