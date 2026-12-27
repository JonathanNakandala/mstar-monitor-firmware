//! Three-register arithmetic and logic, two-register forms, register-immediate on one register, conditional moves.
//!
//! Flag rules (SLEIGH macros): `add` sets CY to the carry; `sub` sets CY to `a < b`; `addc`/`subb` take CY in and set
//! it as `carry(a,b) || carry(a+b,in)` and `a<b || a-b<in`; none writes OV [C]. The compare flag F is untouched.
//! The pure cores are word-generic ([`crate::word::Word`]); `exec` applies them to the CPU state.

use super::{Flow, unknown};
use crate::Cpu;
use crate::flags::{CY, OV};
use crate::quirks::Quirks;
use crate::spr::MUL_HIGH;
use crate::word::{AluOut, Word};
use emu_aeon_decode::{AluInsn, AluOp, AluRiOp, AluRrOp, Src};
use emu_core::EmuResult;

/// Pure three-register ALU: `(result, cy_out, mul_high)` of `op` on `a`, `b` with carry-in `cy_in` and the quirk
/// switches (`mul_sets_high`). `Div`/`Divu` need `b != 0`; the executor checks that before calling.
pub fn alu<W: Word>(op: AluOp, a: W, b: W, cy_in: W::Bit, quirks: &Quirks) -> AluOut<W> {
    let (cy, amount) = (W::bit_word(cy_in), b.and(W::lit(31)));
    let mut out = AluOut::value(W::lit(0));
    out.result = match op {
        AluOp::Add => {
            out.cy = Some(a.carry(b));
            a.add(b)
        }
        AluOp::Sub => {
            out.cy = Some(a.ltu(b));
            a.sub(b)
        }
        AluOp::Subb => {
            let diff = a.sub(b);
            out.cy = Some(W::bit_or(a.ltu(b), diff.ltu(cy)));
            diff.sub(cy)
        }
        AluOp::Addc => {
            let sum = a.add(b);
            out.cy = Some(W::bit_or(a.carry(b), sum.carry(cy)));
            sum.add(cy)
        }
        AluOp::Mul => {
            if quirks.mul_sets_high {
                out.mul_high = Some(a.mulhs(b));
            }
            a.mul(b)
        }
        AluOp::Mulu => {
            out.mul_high = Some(a.mulhu(b));
            a.mul(b)
        }
        // INT_MIN / -1 wraps to INT_MIN: the Python `int(a / b) & 0xffffffff` gives 0x80000000 as well.
        AluOp::Div => a.sdiv(b),
        AluOp::Divu => a.udiv(b),
        AluOp::And => a.and(b),
        AluOp::Or => a.or(b),
        AluOp::Xor => a.xor(b),
        AluOp::Nand => a.and(b).not(),
        AluOp::Sll => a.shl(amount),
        AluOp::Srl => a.shr(amount),
        AluOp::Sra => a.sar(amount),
        AluOp::Ror => a.ror(amount),
    };
    out
}

/// Pure two-register ALU on destination `d` and source `a`; `None` for `Fl1` (no semantics).
pub fn alu_rr<W: Word>(op: AluRrOp, d: W, a: W) -> Option<AluOut<W>> {
    let mut out = AluOut::value(W::lit(0));
    out.result = match op {
        AluRrOp::Mov => a,
        AluRrOp::Add => {
            out.cy = Some(d.carry(a));
            d.add(a)
        }
        AluRrOp::Extbz => a.and(W::lit(0xff)),
        AluRrOp::Extbs => a.sext8(),
        AluRrOp::Exthz => a.and(W::lit(0xffff)),
        AluRrOp::Exths => a.sext16(),
        AluRrOp::Ff1 => a.ff1(),
        // The SLEIGH module gives `lzcount(a) - 33 * (a == 0)`: 0 gives -1, as the vendor simulator does [C].
        AluRrOp::Clz => a.clz(),
        AluRrOp::Fl1 => return None,
    };
    Some(out)
}

/// Pure register-immediate-on-one-register ALU on destination value `d` and immediate `imm` (already 32 bits).
pub fn alu_ri<W: Word>(op: AluRiOp, d: W, imm: W) -> AluOut<W> {
    let mut out = AluOut::value(W::lit(0));
    out.result = match op {
        AluRiOp::Movi => imm,
        AluRiOp::Addi => {
            out.cy = Some(d.carry(imm));
            d.add(imm)
        }
        AluRiOp::Movhi => imm.shl(W::lit(16)),
    };
    out
}

/// Writes the optional CY, OV and multiply-high results of `out`; returns the result value.
pub(super) fn apply(cpu: &mut Cpu, out: AluOut<u32>) -> u32 {
    if let Some(cy) = out.cy {
        cpu.set_flag(CY, cy);
    }
    if let Some(ov) = out.ov {
        cpu.set_flag(OV, ov);
    }
    if let Some(h) = out.mul_high {
        cpu.sprs.set(MUL_HIGH, h);
    }
    out.result
}

fn src(cpu: &Cpu, s: Src) -> u32 {
    match s {
        Src::Reg(r) => cpu.reg(r),
        Src::Imm(i) => i as u32,
    }
}

/// Executes an `Alu` instruction. `pc` is only used for error messages.
pub(crate) fn exec(cpu: &mut Cpu, insn: &AluInsn, pc: u32, len: u32) -> EmuResult<Flow> {
    match insn {
        AluInsn::Rrr { op, rd, ra, rb, .. } => {
            let (a, b) = (cpu.reg(*ra), cpu.reg(*rb));
            if b == 0 && matches!(op, AluOp::Div | AluOp::Divu) {
                return super::divide_by_zero(cpu, pc, len);
            }
            let cy_in = cpu.f.get(CY).copied().unwrap_or(0) != 0;
            let v = apply(cpu, alu(*op, a, b, cy_in, &cpu.quirks));
            cpu.set_reg(*rd, v);
        }
        AluInsn::Rri { .. } => return super::alu_imm::exec(cpu, insn, pc),
        AluInsn::Rr { op, rd, ra, .. } => {
            let out = alu_rr(*op, cpu.reg(*rd), cpu.reg(*ra)).ok_or_else(|| unknown(pc, 0))?;
            let v = apply(cpu, out);
            cpu.set_reg(*rd, v);
        }
        AluInsn::Ri { op, rd, imm, .. } => {
            let v = apply(cpu, alu_ri(*op, cpu.reg(*rd), *imm as u32));
            cpu.set_reg(*rd, v);
        }
        AluInsn::Cmov { rd, a, b, .. } => {
            // SLEIGH: `if (F) goto <choose_a>; rD = b; goto inst_next; <choose_a> rD = a`. `translate.py` turns the
            // `goto inst_next` into a block exit, so with F clear the Python block ENDS after the instruction and with F
            // set it goes on [C: found by the stage 1 boot differential]. `Flow::Jump(next)` reproduces that.
            let v = src(cpu, if cpu.flag() { *a } else { *b });
            cpu.set_reg(*rd, v);
            if !cpu.flag() {
                return Ok(Flow::Jump(pc.wrapping_add(len)));
            }
        }
    }
    Ok(Flow::Next)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::flags::{F, OV};
    use emu_aeon_decode::Enc;
    use emu_core::{EmuError, Reg};

    fn r(n: u8) -> Reg {
        Reg::new(n).unwrap()
    }

    fn run(cpu: &mut Cpu, insn: &AluInsn) -> Flow {
        exec(cpu, insn, 0x1000, 3).unwrap()
    }

    fn rrr3(op: AluOp) -> AluInsn {
        AluInsn::Rrr { enc: Enc::Medium, op, rd: r(3), ra: r(4), rb: r(5) }
    }

    #[test]
    fn add_sets_carry_and_leaves_overflow_and_f() {
        let mut c = Cpu::new();
        (c.r[4], c.r[5], c.f) = (u32::MAX, 1, [1, 0, 1]);
        run(&mut c, &rrr3(AluOp::Add));
        assert_eq!((c.r[3], c.f), (0, [1, 1, 1]));
    }

    #[test]
    fn sub_sets_borrow_and_subb_addc_chain_a_64_bit_value() {
        let mut c = Cpu::new();
        (c.r[4], c.r[5]) = (1, 2);
        run(&mut c, &rrr3(AluOp::Sub));
        assert_eq!((c.r[3], c.f[CY]), (u32::MAX, 1));
        // 0x1_0000_0000 - 1 as (hi, lo) pairs: lo borrows, hi takes the borrow in
        (c.r[4], c.r[5]) = (0, 1);
        run(&mut c, &rrr3(AluOp::Sub));
        (c.r[4], c.r[5]) = (1, 0);
        run(&mut c, &rrr3(AluOp::Subb));
        assert_eq!((c.r[3], c.f[CY]), (0, 0));
        (c.r[4], c.r[5], c.f[CY]) = (u32::MAX, 0, 1);
        run(&mut c, &rrr3(AluOp::Addc));
        assert_eq!((c.r[3], c.f[CY]), (0, 1));
    }

    #[test]
    fn mulu_writes_the_high_word_and_signed_mul_does_only_with_the_switch_on() {
        let mut c = Cpu::new();
        (c.r[4], c.r[5]) = (0xffff_ffff, 0xffff_ffff);
        run(&mut c, &rrr3(AluOp::Mulu));
        assert_eq!((c.r[3], c.sprs.get(MUL_HIGH)), (1, 0xffff_fffe));
        c.quirks.mul_sets_high = false; // the old reading; default ON; the Mulu high word stays
        run(&mut c, &rrr3(AluOp::Mul));
        assert_eq!((c.r[3], c.sprs.get(MUL_HIGH)), (1, 0xffff_fffe));
        c.quirks.mul_sets_high = true;
        run(&mut c, &rrr3(AluOp::Mul));
        assert_eq!(c.sprs.get(MUL_HIGH), 0, "(-1) * (-1) = 1, high word 0");
    }

    #[test]
    fn division_by_zero_stops_and_int_min_over_minus_one_wraps() {
        let mut c = Cpu::new();
        (c.r[4], c.r[5]) = (7, 0);
        assert!(
            matches!(exec(&mut c, &rrr3(AluOp::Div), 0x40, 3), Err(EmuError::Stuck(m)) if m.starts_with("division by zero"))
        );
        (c.r[4], c.r[5]) = (0x8000_0000, u32::MAX);
        run(&mut c, &rrr3(AluOp::Div));
        assert_eq!(c.r[3], 0x8000_0000);
        (c.r[4], c.r[5]) = (u32::MAX, 2);
        run(&mut c, &rrr3(AluOp::Div));
        assert_eq!(c.r[3], 0, "-1 / 2 truncates toward zero");
        run(&mut c, &rrr3(AluOp::Divu));
        assert_eq!(c.r[3], 0x7fff_ffff);
    }

    #[test]
    fn shifts_use_the_low_five_bits_and_ror_by_zero_is_identity() {
        let mut c = Cpu::new();
        (c.r[4], c.r[5]) = (0x8000_0001, 33);
        run(&mut c, &rrr3(AluOp::Sll));
        assert_eq!(c.r[3], 2);
        run(&mut c, &rrr3(AluOp::Sra));
        assert_eq!(c.r[3], 0xc000_0000);
        c.r[5] = 32;
        run(&mut c, &rrr3(AluOp::Ror));
        assert_eq!(c.r[3], 0x8000_0001);
    }

    #[test]
    fn two_register_forms() {
        let mut c = Cpu::new();
        let rr = |op| AluInsn::Rr { enc: Enc::Medium, op, rd: r(3), ra: r(4) };
        c.r[4] = 0x1234_80f0;
        for (op, want) in [
            (AluRrOp::Extbz, 0xf0),
            (AluRrOp::Extbs, 0xffff_fff0),
            (AluRrOp::Exthz, 0x80f0),
            (AluRrOp::Exths, 0xffff_80f0),
        ] {
            run(&mut c, &rr(op));
            assert_eq!(c.r[3], want, "{op:?}");
        }
        (c.r[4], c.r[3]) = (0x0000_0008, 0);
        run(&mut c, &rr(AluRrOp::Ff1));
        assert_eq!(c.r[3], 4);
        run(&mut c, &rr(AluRrOp::Clz));
        assert_eq!(c.r[3], 28);
        c.r[4] = 0;
        run(&mut c, &rr(AluRrOp::Ff1));
        assert_eq!(c.r[3], 0);
        run(&mut c, &rr(AluRrOp::Clz));
        assert_eq!(c.r[3], u32::MAX, "the vendor simulator gives -1 for zero");
    }

    #[test]
    fn cmov_takes_a_when_f_is_set_and_ends_the_block_when_it_is_clear() {
        let mut c = Cpu::new();
        let cmov = AluInsn::Cmov { enc: Enc::Medium, rd: r(3), a: Src::Reg(r(4)), b: Src::Imm(-5) };
        (c.r[4], c.f[F]) = (9, 1);
        assert_eq!(run(&mut c, &cmov), Flow::Next);
        assert_eq!(c.r[3], 9);
        c.f[F] = 0;
        assert_eq!(run(&mut c, &cmov), Flow::Jump(0x1003));
        assert_eq!((c.r[3], c.f[OV]), (-5i32 as u32, 0));
    }

    #[test]
    fn immediate_one_register_forms() {
        let mut c = Cpu::new();
        let ri = |op, imm| AluInsn::Ri { enc: Enc::Short, op, rd: r(3), imm };
        c.r[3] = 5;
        run(&mut c, &ri(AluRiOp::Movhi, 0x12));
        assert_eq!(c.r[3], 0x12_0000);
        run(&mut c, &ri(AluRiOp::Movi, -2));
        assert_eq!(c.r[3], 0xffff_fffe);
        run(&mut c, &ri(AluRiOp::Addi, 2));
        assert_eq!((c.r[3], c.f[CY]), (0, 1));
    }
}
