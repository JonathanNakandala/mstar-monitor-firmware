//! Vendor extension instructions, executed only with `Quirks::ext_insn` on (default off, so the reference emulator, which has
//! no semantics for them, stays the reference). Each meaning was fixed by running it in the vendor
//! simulator [C] (the recorded cases are not in this repository); what no case pins (the stack direction, edge operands) is marked [I].
//!
//! * `bn.fl1 rD,rA`: 32 minus the leading zeros of rA, 0 for 0 (the highest set bit, 1 based; `ff1` is the lowest) [C].
//! * `bt.push rA` / `bt.pop rD`: r1 moves down by 4 and the word goes to `[r1]` / the word at `[r1]` comes back and r1
//!   moves up by 4. The case pins the round trip and r1 restored; the direction is [I].
//! * `bn.msw off(rA),rB,c` stores `c + 2` registers rB, rB+1 ... as words from `rA + off`; `bn.mlwz rD,off(rA),c` loads
//!   `c + 2` words into rD, rD+1 ... [C]; register numbers wrap at 32 [I].
//! * `bg.divl rD,rA,rB,b` = `(rA << b) / rB` signed, truncating; `bg.divlu` is the unsigned form. `bg.divlr` and
//!   `bg.divlru` first add half the divisor (truncated towards zero) to the shifted dividend [C]. The quotient is wider
//!   than a register: the low word goes to rD, the high word to SPR 0x2808 [I: vendor simulator, 1,021 random cases].
//!   Division by zero is the same exception as `bn.div`'s (`divide_by_zero` in `groups`).

use super::{Flow, unknown};
use crate::Cpu;
use crate::memory::CpuMemory;
use crate::spr::MUL_HIGH;
use emu_aeon_decode::{AluInsn, AluRrOp, ExtInsn, Insn, Operand};
use emu_core::{Addr, EmuError, EmuResult, Reg, Width};

/// True if the instruction has semantics here (and `ext_insn` is on).
pub(crate) fn handles(insn: &Insn) -> bool {
    match insn {
        Insn::Alu(AluInsn::Rr { op: AluRrOp::Fl1, .. }) => true,
        Insn::Ext(e) => matches!(
            e.name(),
            "bt.push" | "bt.pop" | "bn.msw" | "bn.mlwz" | "bg.divl" | "bg.divlr" | "bg.divlu" | "bg.divlru"
        ),
        _ => false,
    }
}

fn reg_at(base: Reg, i: u32) -> Reg {
    Reg::new(((base.index() + i as usize) & 31) as u8).unwrap_or(base)
}

fn word_addr(cpu: &Cpu, pc: u32, addr: u32, store: bool) -> EmuResult<Addr> {
    let a = Addr::new(addr);
    if !a.is_aligned(Width::Word) {
        crate::sink::fault(&cpu.exec_tag, pc, if store { "store4" } else { "load4" }, addr);
        if cpu.traps.alignment {
            return Err(EmuError::Misaligned { addr: a, width: Width::Word });
        }
    }
    Ok(a)
}

/// The 64-bit quotient of `(a << shift) / b` (`b != 0`), signed or unsigned, with the rounding forms' bias.
fn divl(a: u32, b: u32, shift: u32, signed: bool, round: bool) -> u64 {
    let wide = |v: u32| if signed { i128::from(v as i32) } else { i128::from(v) };
    let (mut n, d) = (wide(a) << (shift & 63), wide(b));
    if round {
        n += d / 2;
    }
    (n / d) as u64
}

fn ext(cpu: &mut Cpu, mem: &mut dyn CpuMemory, e: &ExtInsn, pc: u32, len: u32) -> EmuResult<Flow> {
    let r1 = Reg::new(1).map_err(|_| unknown(pc, 0))?;
    match (e.name(), e.operands()) {
        ("bt.push", [Operand::Reg(src)]) => {
            let (value, sp) = (cpu.reg(*src), cpu.reg(r1).wrapping_sub(4));
            mem.store(word_addr(cpu, pc, sp, true)?, Width::Word, value)?;
            cpu.set_reg(r1, sp);
        }
        ("bt.pop", [Operand::Reg(dst)]) => {
            let sp = cpu.reg(r1);
            let value = mem.load(word_addr(cpu, pc, sp, false)?, Width::Word)?;
            cpu.set_reg(r1, sp.wrapping_add(4));
            cpu.set_reg(*dst, value);
        }
        ("bn.msw", [Operand::Mem { off, base }, Operand::Reg(first), Operand::Imm(extra)]) => {
            let at = cpu.reg(*base).wrapping_add(*off as u32);
            for i in 0..(*extra as u32 + 2) {
                let value = cpu.reg(reg_at(*first, i));
                mem.store(word_addr(cpu, pc, at.wrapping_add(4 * i), true)?, Width::Word, value)?;
            }
        }
        ("bn.mlwz", [Operand::Reg(first), Operand::Mem { off, base }, Operand::Imm(extra)]) => {
            let at = cpu.reg(*base).wrapping_add(*off as u32);
            for i in 0..(*extra as u32 + 2) {
                let value = mem.load(word_addr(cpu, pc, at.wrapping_add(4 * i), false)?, Width::Word)?;
                cpu.set_reg(reg_at(*first, i), value);
            }
        }
        (
            name @ ("bg.divl" | "bg.divlr" | "bg.divlu" | "bg.divlru"),
            [Operand::Reg(dst), Operand::Reg(num), Operand::Reg(den), Operand::Imm(shift)],
        ) => {
            if cpu.reg(*den) == 0 {
                return super::divide_by_zero(cpu, pc, len);
            }
            let (signed, round) = (!name.ends_with('u'), name.contains("lr"));
            let q = divl(cpu.reg(*num), cpu.reg(*den), *shift as u32, signed, round);
            cpu.sprs.set(MUL_HIGH, (q >> 32) as u32);
            cpu.set_reg(*dst, q as u32);
        }
        _ => return Err(unknown(pc, 0)),
    }
    Ok(Flow::Next)
}

/// Executes an instruction for which [`handles`] is true.
pub(crate) fn exec(cpu: &mut Cpu, mem: &mut dyn CpuMemory, insn: &Insn, pc: u32, len: u32) -> EmuResult<Flow> {
    match insn {
        Insn::Alu(AluInsn::Rr { rd, ra, .. }) => {
            let a = cpu.reg(*ra);
            cpu.set_reg(*rd, 32 - a.leading_zeros());
            Ok(Flow::Next)
        }
        Insn::Ext(e) => ext(cpu, mem, e, pc, len),
        _ => Err(unknown(pc, 0)),
    }
}
