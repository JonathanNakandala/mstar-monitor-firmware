//! Register-immediate arithmetic (`addi`, `andi`, `ori`, `xori`, `muli`, `addic`, shifts and rotates by a constant).

use super::{Flow, alu::apply, unknown};
use crate::Cpu;
use crate::flags::CY;
use crate::word::{AluOut, Word};
use emu_aeon_decode::{AluImmOp, AluInsn};
use emu_core::EmuResult;

/// Pure register-immediate ALU: `a` op `k` with carry-in `cy_in` (only `Addic` reads it).
///
/// `bg.addic` (SLEIGH `addci_maybe`) is add with the carry flag as carry-in, CY and OV from both additions.
/// SLEIGH `fullAdd`: `CY = carry(a,b); OV = scarry(a,b); r = a+b; CY = CY || carry(r, cin); OV = OV ^^ scarry(r, cin);
/// r = r + cin` where `cin` is the CY before the instruction [C].
pub fn alu_imm<W: Word>(op: AluImmOp, a: W, k: W, cy_in: W::Bit) -> AluOut<W> {
    let mut out = AluOut::value(W::lit(0));
    out.result = match op {
        AluImmOp::Addi => {
            out.cy = Some(a.carry(k));
            a.add(k)
        }
        AluImmOp::Andi => a.and(k),
        AluImmOp::Ori => a.or(k),
        AluImmOp::Xori => a.xor(k),
        AluImmOp::Muli => a.mul(k),
        AluImmOp::Addic => {
            let cin = W::bit_word(cy_in);
            let sum = a.add(k);
            out.cy = Some(W::bit_or(a.carry(k), sum.carry(cin)));
            out.ov = Some(W::bit_xor(a.scarry(k), sum.scarry(cin)));
            sum.add(cin)
        }
        AluImmOp::Slli => a.shl(k),
        AluImmOp::Srli => a.shr(k),
        AluImmOp::Srai => a.sar(k),
        AluImmOp::Rori => a.ror(k.and(W::lit(31))),
    };
    out
}

/// Executes an `AluInsn::Rri`.
pub(super) fn exec(cpu: &mut Cpu, insn: &AluInsn, pc: u32) -> EmuResult<Flow> {
    let AluInsn::Rri { op, rd, ra, imm, .. } = insn else { return Err(unknown(pc, 0)) };
    let cy_in = cpu.f.get(CY).copied().unwrap_or(0) != 0;
    let a = cpu.reg(*ra);
    let mut out = alu_imm(*op, a, *imm as u32, cy_in);
    // `bg.muli` keeps the high word of the signed product in SPR 0x2808, as `bn.mul` does [I: vendor simulator].
    if *op == AluImmOp::Muli && cpu.quirks.mul_sets_high {
        out.mul_high = Some(a.mulhs(*imm as u32));
    }
    let v = apply(cpu, out);
    cpu.set_reg(*rd, v);
    Ok(Flow::Next)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::flags::OV;
    use crate::spr::MUL_HIGH;
    use emu_aeon_decode::Enc;
    use emu_core::Reg;

    fn run(cpu: &mut Cpu, op: AluImmOp, imm: i32) {
        let rri = AluInsn::Rri { enc: Enc::Long, op, rd: Reg::new(3).unwrap(), ra: Reg::new(4).unwrap(), imm };
        super::exec(cpu, &rri, 0).unwrap();
    }

    #[test]
    fn addic_adds_the_carry_and_sets_carry_and_overflow_from_both_additions() {
        let mut c = Cpu::new();
        (c.r[4], c.f[CY]) = (0x7fff_ffff, 1);
        run(&mut c, AluImmOp::Addic, 0);
        assert_eq!((c.r[3], c.f[CY], c.f[OV]), (0x8000_0000, 0, 1), "overflow comes from adding the carry");
        (c.r[4], c.f[CY]) = (u32::MAX, 1);
        run(&mut c, AluImmOp::Addic, 0);
        assert_eq!((c.r[3], c.f[CY], c.f[OV]), (0, 1, 0));
        (c.r[4], c.f[CY]) = (0x7fff_ffff, 0);
        run(&mut c, AluImmOp::Addic, 1);
        assert_eq!((c.r[3], c.f[CY], c.f[OV]), (0x8000_0000, 0, 1));
    }

    #[test]
    fn muli_keeps_the_signed_high_word_unless_the_switch_is_off() {
        let mut c = Cpu::new();
        c.r[4] = 0x1000_0000;
        run(&mut c, AluImmOp::Muli, -32768);
        assert_eq!((c.r[3], c.sprs.get(MUL_HIGH)), (0, 0xffff_f800));
        c.quirks.mul_sets_high = false;
        run(&mut c, AluImmOp::Muli, 32);
        assert_eq!((c.r[3], c.sprs.get(MUL_HIGH)), (0, 0xffff_f800));
    }

    #[test]
    fn logic_and_shift_immediates() {
        let mut c = Cpu::new();
        c.r[4] = 0x8000_00f1;
        for (op, imm, want) in [
            (AluImmOp::Andi, 0xff, 0xf1),
            (AluImmOp::Ori, 0xff00, 0x8000_fff1),
            (AluImmOp::Xori, -1, 0x7fff_ff0e),
            (AluImmOp::Slli, 4, 0x0000_0f10),
            (AluImmOp::Srli, 4, 0x0800_000f),
            (AluImmOp::Srai, 4, 0xf800_000f),
            (AluImmOp::Rori, 4, 0x1800_000f),
            (AluImmOp::Muli, -1, 0x7fff_ff0f),
        ] {
            run(&mut c, op, imm);
            assert_eq!(c.r[3], want, "{op:?}");
        }
    }
}
