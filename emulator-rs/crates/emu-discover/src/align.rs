//! Which instruction of a straight-line block made each register access. The run executes whole blocks (the semantics the
//! reference uses: code is fetched when the block starts, which matters where a store changes what the flash window shows),
//! so the pc of an access is recovered afterwards: the block's instructions are decoded, effective addresses are computed
//! from the registers at block start, and each recorded access is matched, in order, to the next memory instruction of the
//! right kind and width whose address agrees.

use emu_aeon_decode::{AluImmOp, AluInsn, AluOp, AluRiOp, AluRrOp, Insn, MemInsn};

/// One recorded access: address, width, store?, value (loads).
pub(crate) type Access = (u32, u8, bool, Option<u32>);

fn set(regs: &mut [Option<u32>; 32], r: emu_core::Reg, v: Option<u32>) {
    if let Some(s) = regs.get_mut(r.index() as usize) {
        *s = if r.index() == 0 { Some(0) } else { v };
    }
}

fn get(regs: &[Option<u32>; 32], r: emu_core::Reg) -> Option<u32> {
    if r.index() == 0 { Some(0) } else { regs.get(r.index() as usize).copied().flatten() }
}

/// Updates the known register values past one non-memory instruction.
fn eval(regs: &mut [Option<u32>; 32], insn: &Insn) {
    match insn {
        Insn::Alu(AluInsn::Rri { op, rd, ra, imm, .. }) => {
            let (a, i) = (get(regs, *ra), *imm as u32);
            let v = a.and_then(|a| match op {
                AluImmOp::Addi => Some(a.wrapping_add(i)),
                AluImmOp::Andi => Some(a & i),
                AluImmOp::Ori => Some(a | i),
                AluImmOp::Xori => Some(a ^ (*imm as u32)),
                AluImmOp::Slli => Some(a << (i & 31)),
                AluImmOp::Srli => Some(a >> (i & 31)),
                _ => None,
            });
            set(regs, *rd, v);
        }
        Insn::Alu(AluInsn::Ri { op, rd, imm, .. }) => {
            let cur = get(regs, *rd);
            let v = match op {
                AluRiOp::Movi => Some(*imm as u32),
                AluRiOp::Movhi => Some((*imm as u32) << 16),
                AluRiOp::Addi => cur.map(|c| c.wrapping_add(*imm as u32)),
            };
            set(regs, *rd, v);
        }
        Insn::Alu(AluInsn::Rr { op, rd, ra, .. }) => {
            let (a, d) = (get(regs, *ra), get(regs, *rd));
            let v = match op {
                AluRrOp::Mov => a,
                AluRrOp::Add => a.zip(d).map(|(a, d)| a.wrapping_add(d)),
                AluRrOp::Extbz => a.map(|a| a & 0xff),
                AluRrOp::Exthz => a.map(|a| a & 0xffff),
                _ => None,
            };
            set(regs, *rd, v);
        }
        Insn::Alu(AluInsn::Rrr { op, rd, ra, rb, .. }) => {
            let v = get(regs, *ra).zip(get(regs, *rb)).and_then(|(a, b)| match op {
                AluOp::Add => Some(a.wrapping_add(b)),
                AluOp::Sub => Some(a.wrapping_sub(b)),
                AluOp::And => Some(a & b),
                AluOp::Or => Some(a | b),
                AluOp::Xor => Some(a ^ b),
                _ => None,
            });
            set(regs, *rd, v);
        }
        Insn::Mem(MemInsn::Store { .. }) | Insn::Cmp(_) | Insn::Sys(_) | Insn::Cache(_) | Insn::Branch(_) => {}
        other => {
            if let Some(emu_aeon_decode::Operand::Reg(r)) = other.operands().first() {
                set(regs, *r, None);
            }
        }
    }
}

/// For each access (in order), the index in `block` of the instruction that made it, or `None` if no memory instruction of
/// that kind and width agrees. `block` holds only the instructions that executed; `regs` are the registers at block start.
pub(crate) fn align(block: &[(u32, Insn, usize)], regs: &[u32; 32], accesses: &[Access]) -> Vec<Option<usize>> {
    let mut known: [Option<u32>; 32] = regs.map(Some);
    let mut ea: Vec<(usize, bool, usize, Option<u32>)> = Vec::new();
    // Effective addresses with the register state before each memory instruction.
    let mut states = Vec::with_capacity(block.len());
    for (i, (_, insn, _)) in block.iter().enumerate() {
        match insn {
            Insn::Mem(MemInsn::Load { width, ra, off, .. }) => {
                ea.push((i, false, width.bytes(), get(&known, *ra).map(|b| b.wrapping_add(*off as u32))))
            }
            Insn::Mem(MemInsn::Store { width, ra, off, .. }) => {
                ea.push((i, true, width.bytes(), get(&known, *ra).map(|b| b.wrapping_add(*off as u32))))
            }
            _ => {}
        }
        states.push(known);
        eval(&mut known, insn);
        // A load's destination is only known if it was an access we matched; leave it unknown here.
        if let Insn::Mem(MemInsn::Load { rd, .. }) = insn {
            set(&mut known, *rd, None);
        }
    }
    let mut out = Vec::with_capacity(accesses.len());
    let mut next = 0usize;
    for (addr, size, write, _) in accesses {
        let hit = ea
            .iter()
            .enumerate()
            .skip(next)
            .find(|(_, (_, w, n, a))| w == write && *n == usize::from(*size) && a.is_none_or(|a| a == *addr));
        match hit {
            Some((k, (i, ..))) => {
                out.push(Some(*i));
                next = k + 1;
            }
            None => out.push(None),
        }
    }
    let _ = states;
    out
}
