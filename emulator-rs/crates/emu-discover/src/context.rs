//! The decoded neighbourhood of a register read: what the loaded value is masked with, compared against and branched on,
//! up to the next branch. A small forward data-flow over at most [`WINDOW`] instructions; it never executes anything.

use crate::testexpr::{BranchUse, Test, Use};
use emu_aeon_decode::{AluImmOp, AluInsn, AluOp, AluRrOp, BranchInsn, CmpInsn, Cond, Insn, MemInsn};
use emu_core::Reg;

/// Instructions looked at after the load.
pub(crate) const WINDOW: usize = 24;

#[derive(Clone, Copy)]
struct Tracked {
    mask: u32,
    shift: u32,
    sext: u32,
}

fn width_mask(bytes: u32) -> u32 {
    if bytes >= 4 { u32::MAX } else { (1u32 << (8 * bytes)) - 1 }
}

/// Mirrors a condition for swapped operands (`k cond x` as `x cond' k'`); returns the new condition and constant.
fn swap(cond: Cond, k: i32) -> Option<(Cond, i32)> {
    match cond {
        Cond::Eq | Cond::Ne => Some((cond, k)),
        Cond::Les => Some((Cond::Gts, k.checked_sub(1)?)),
        Cond::Leu => Some((Cond::Gtu, k.checked_sub(1)?)),
        Cond::Gts => Some((Cond::Les, k.checked_sub(1)?)),
        Cond::Gtu => Some((Cond::Leu, k.checked_sub(1)?)),
    }
}

struct Flow {
    t: [Option<Tracked>; 32],
    k: [Option<u32>; 32],
    flag: Option<Test>,
    out: Use,
}

impl Flow {
    fn tracked(&self, r: Reg) -> Option<Tracked> {
        self.t.get(r.index() as usize).copied().flatten()
    }

    fn set(&mut self, r: Reg, v: Option<Tracked>, k: Option<u32>) {
        if let Some(s) = self.t.get_mut(r.index() as usize) {
            *s = v;
        }
        if let Some(s) = self.k.get_mut(r.index() as usize) {
            *s = k;
        }
    }

    fn konst(&self, r: Reg) -> Option<u32> {
        if r.index() == 0 { Some(0) } else { self.k.get(r.index() as usize).copied().flatten() }
    }

    fn test(&mut self, tr: Tracked, cond: Cond, imm: i32) -> Test {
        let t = Test { mask: tr.mask, shift: tr.shift, sext: tr.sext, cond, imm };
        self.out.tests.push(t);
        t
    }

    fn alu(&mut self, i: &AluInsn) {
        match i {
            AluInsn::Rri { op, rd, ra, imm, .. } => {
                let (tr, kn) = (self.tracked(*ra), self.konst(*ra));
                let imm_u = *imm as u32;
                let new = tr.and_then(|t| match op {
                    AluImmOp::Andi => Some(Tracked { mask: t.mask & imm_u, sext: 0, ..t }),
                    AluImmOp::Srli if t.shift == 0 => Some(Tracked { shift: imm_u & 31, sext: 0, ..t }),
                    _ => None,
                });
                if tr.is_some() && new.is_none() {
                    self.out.used = true;
                }
                let k = kn.and_then(|v| match op {
                    AluImmOp::Ori => Some(v | imm_u),
                    AluImmOp::Addi => Some(v.wrapping_add(imm_u)),
                    AluImmOp::Andi => Some(v & imm_u),
                    _ => None,
                });
                self.set(*rd, new, k);
            }
            AluInsn::Rr { op, rd, ra, .. } => {
                let tr = self.tracked(*ra);
                let (new, k) = match op {
                    AluRrOp::Mov => (tr, self.konst(*ra)),
                    AluRrOp::Extbz => (tr.map(|t| Tracked { mask: t.mask & 0xff, sext: 0, ..t }), None),
                    AluRrOp::Extbs => (tr.map(|t| Tracked { mask: t.mask & 0xff, sext: 8, ..t }), None),
                    AluRrOp::Exthz => (tr.map(|t| Tracked { mask: t.mask & 0xffff, sext: 0, ..t }), None),
                    AluRrOp::Exths => (tr.map(|t| Tracked { mask: t.mask & 0xffff, sext: 16, ..t }), None),
                    _ => (None, None),
                };
                if tr.is_some() && new.is_none() {
                    self.out.used = true;
                }
                self.set(*rd, new, k);
            }
            AluInsn::Rrr { op, rd, ra, rb, .. } => {
                let (ta, tb) = (self.tracked(*ra), self.tracked(*rb));
                let m = |c: Option<u32>, t: Option<Tracked>| {
                    t.zip(c).map(|(t, c)| Tracked { mask: t.mask & c, sext: 0, ..t })
                };
                let new = match op {
                    AluOp::And => m(self.konst(*rb), ta).or_else(|| m(self.konst(*ra), tb)),
                    _ => None,
                };
                if (ta.is_some() || tb.is_some()) && new.is_none() {
                    self.out.used = true;
                }
                self.set(*rd, new, None);
            }
            other => self.generic_write(&Insn::Alu(other.clone())),
        }
    }

    fn alu_ri(&mut self, insn: &Insn) {
        // `movhi`, `movi`, `addi` of one register: constants for later register compares.
        let text = insn.mnemonic();
        let base = text.split_once('.').map_or(text.as_str(), |p| p.1);
        let ops = insn.operands();
        if let [emu_aeon_decode::Operand::Reg(rd), emu_aeon_decode::Operand::Imm(v)] = ops.as_slice() {
            let cur = self.konst(*rd);
            let k = match base {
                "movhi" => Some((*v as u32) << 16),
                "movi" => Some(*v as u32),
                "addi" => cur.map(|c| c.wrapping_add(*v as u32)),
                _ => None,
            };
            if self.tracked(*rd).is_some() && k.is_none() {
                self.out.used = true;
            }
            self.set(*rd, None, k);
        }
    }

    /// An instruction that is not modelled: its first register operand is taken to be overwritten.
    fn generic_write(&mut self, insn: &Insn) {
        if let Some(emu_aeon_decode::Operand::Reg(r)) = insn.operands().first() {
            if self.tracked(*r).is_some() {
                self.out.used = true;
            }
            self.set(*r, None, None);
        }
    }
}

/// The use of the value loaded by the instruction at `load_pc` into `rd` with `width_bytes`, from the instructions that
/// follow it (`after`: address and instruction, in order).
#[must_use]
pub fn analyze(load_pc: u32, rd: Reg, width_bytes: u32, after: &[(u32, Insn)]) -> Use {
    analyze_from(load_pc, (rd, width_bytes, false), after, None)
}

/// As [`analyze`]; with `ret` the instructions in `after` continue past the first `jr` (they are the caller's code after
/// the return to `ret`, which is then the address a loop back edge is compared with).
#[must_use]
pub fn analyze_from(
    load_pc: u32,
    (rd, width_bytes, signed): (Reg, u32, bool),
    after: &[(u32, Insn)],
    ret: Option<u32>,
) -> Use {
    let chained = ret.is_some();
    let mut loop_ref = load_pc;
    let mut f = Flow { t: [None; 32], k: [None; 32], flag: None, out: Use::default() };
    f.set(
        rd,
        Some(Tracked {
            mask: width_mask(width_bytes),
            shift: 0,
            sext: if signed && width_bytes < 4 { 8 * width_bytes } else { 0 },
        }),
        None,
    );
    for (n, (at, insn)) in after.iter().take(WINDOW).enumerate() {
        match insn {
            Insn::Alu(a @ AluInsn::Ri { .. }) => {
                let _ = a;
                f.alu_ri(insn);
            }
            Insn::Alu(a) => f.alu(a),
            Insn::Cmp(c) => match c {
                CmpInsn::Ri { cond, ra, imm, .. } => {
                    f.flag = f.tracked(*ra).map(|t| f.test(t, *cond, *imm));
                }
                CmpInsn::Fixed { cond, ra } => {
                    f.flag = f.tracked(*ra).map(|t| f.test(t, *cond, emu_aeon_decode::FIXED_IMMEDIATE));
                }
                CmpInsn::Rr { cond, ra, rb, .. } => {
                    f.flag = match (f.tracked(*ra), f.konst(*rb), f.tracked(*rb), f.konst(*ra)) {
                        (Some(t), Some(k), _, _) => Some(f.test(t, *cond, k as i32)),
                        (_, _, Some(t), Some(k)) => swap(*cond, k as i32).map(|(c, k)| f.test(t, c, k)),
                        (None, _, None, _) => None,
                        _ => {
                            f.out.used = true;
                            None
                        }
                    };
                }
            },
            Insn::Mem(MemInsn::Store { rb, .. }) => {
                if f.tracked(*rb).is_some() {
                    f.out.stored = true;
                }
            }
            Insn::Mem(MemInsn::Load { rd, .. }) => f.set(*rd, None, None),
            Insn::Branch(b) => {
                let is_ret = matches!(b, BranchInsn::JumpReg { link: false, .. });
                let stop = branch(&mut f, loop_ref, *at, b, (after.get(n + 1..).unwrap_or_default(), chained));
                if is_ret && chained {
                    loop_ref = ret.unwrap_or(load_pc);
                }
                if stop {
                    break;
                }
            }
            Insn::Sys(_) | Insn::Spr(_) | Insn::Cache(_) => {}
            other => f.generic_write(other),
        }
    }
    f.out
}

/// Handles a control-flow instruction; true if the scan ends here.
fn branch(f: &mut Flow, load_pc: u32, at: u32, b: &BranchInsn, (rest, chained): (&[(u32, Insn)], bool)) -> bool {
    let (test, target, when_true) = match b {
        BranchInsn::Flag { set, target, .. } => match f.flag {
            Some(t) => (t, *target, *set),
            None => return true,
        },
        BranchInsn::CondRi { cond, ra, imm, target, .. } => match f.tracked(*ra) {
            Some(t) => (Test { mask: t.mask, shift: t.shift, sext: t.sext, cond: *cond, imm: *imm }, *target, true),
            None => return true,
        },
        BranchInsn::CondRr { cond, ra, rb, target, .. } => {
            let t = match (f.tracked(*ra), f.konst(*rb)) {
                (Some(t), Some(k)) => Test { mask: t.mask, shift: t.shift, sext: t.sext, cond: *cond, imm: k as i32 },
                _ => return true,
            };
            (t, *target, true)
        }
        BranchInsn::JumpReg { link: false, .. } if chained => return false,
        BranchInsn::Jump { link: true, .. } | BranchInsn::JumpReg { link: true, .. } => {
            f.out.used |= f.t.iter().any(Option::is_some);
            return true;
        }
        _ => return true,
    };
    if !f.out.tests.contains(&test) {
        f.out.tests.push(test);
    }
    let fall_back_jump = rest.iter().take(3).find_map(|(_, i)| match i {
        Insn::Branch(BranchInsn::Jump { link: false, target, .. }) if *target <= load_pc => Some(*target),
        _ => None,
    });
    f.out.branch = Some(BranchUse {
        test,
        at,
        target,
        taken_when_true: when_true,
        back_edge: target <= load_pc && load_pc - target <= 0x400,
        fall_back_jump,
    });
    true
}
