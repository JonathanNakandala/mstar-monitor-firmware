//! Decoding, and the effect of one instruction that is not a branch on the abstract state.

use crate::value::{State, Val};
use emu_aeon_decode::{AluImmOp, AluInsn, AluOp, AluRiOp, AluRrOp, BranchInsn, Insn, MemInsn, Src, decode, reg_use};
use emu_core::{Addr, Width};

/// A run of code bytes at an address.
#[derive(Clone, Copy)]
pub(crate) struct Code<'a> {
    pub(crate) base: u32,
    pub(crate) bytes: &'a [u8],
}

/// The instruction at `pc`, `None` outside the bytes or when they end inside it.
pub(crate) fn decode_at(code: &Code<'_>, pc: u32) -> Option<(Insn, usize)> {
    let tail = code.bytes.get(pc.checked_sub(code.base)? as usize..)?;
    if tail.is_empty() {
        return None;
    }
    decode(Addr::new(pc), tail).ok()
}

/// A direct or indirect call.
pub(crate) fn is_call(insn: &Insn) -> bool {
    matches!(insn, Insn::Branch(BranchInsn::Jump { link: true, .. } | BranchInsn::JumpReg { link: true, .. }))
}

/// The absolute target of a direct branch.
pub(crate) fn target(insn: &Insn) -> Option<u32> {
    match insn {
        Insn::Branch(
            BranchInsn::Jump { target, .. }
            | BranchInsn::Flag { target, .. }
            | BranchInsn::CondRr { target, .. }
            | BranchInsn::CondRi { target, .. },
        ) => Some(*target),
        _ => None,
    }
}

fn operand(s: &State, src: Src) -> Val {
    match src {
        Src::Reg(r) => s.get(r.index()),
        Src::Imm(i) => Val::Const(i.cast_unsigned()),
    }
}

fn alu(s: &State, i: &AluInsn) -> (usize, Val) {
    match i {
        AluInsn::Rrr { op, rd, ra, rb, .. } => {
            let v = match (op, s.get(ra.index()), s.get(rb.index())) {
                (AluOp::Add, left, right) => left.sum(right),
                (AluOp::Sub, left, Val::Const(n)) => left.add(n.wrapping_neg().cast_signed()),
                (AluOp::Or, left, Val::Const(0)) | (AluOp::Or, Val::Const(0), left) => left,
                (AluOp::Or, Val::Const(x), Val::Const(y)) => Val::Const(x | y),
                (AluOp::And, Val::Const(x), Val::Const(y)) => Val::Const(x & y),
                _ => Val::Unknown,
            };
            (rd.index(), v)
        }
        AluInsn::Rri { op, rd, ra, imm, .. } => {
            let bits = imm.cast_unsigned();
            let v = match (op, s.get(ra.index())) {
                (AluImmOp::Addi, left) => left.add(*imm),
                (AluImmOp::Ori, left) if *imm == 0 => left,
                (AluImmOp::Ori, Val::Const(x)) => Val::Const(x | bits),
                (AluImmOp::Andi, Val::Const(x)) => Val::Const(x & bits),
                (AluImmOp::Slli, Val::Const(x)) => Val::Const(x.wrapping_shl(bits)),
                (AluImmOp::Srli, Val::Const(x)) => Val::Const(x.wrapping_shr(bits)),
                _ => Val::Unknown,
            };
            (rd.index(), v)
        }
        AluInsn::Rr { op, rd, ra, .. } => {
            let v = match op {
                AluRrOp::Mov => s.get(ra.index()),
                AluRrOp::Add => s.get(rd.index()).sum(s.get(ra.index())),
                _ => Val::Unknown,
            };
            (rd.index(), v)
        }
        AluInsn::Ri { op, rd, imm, .. } => {
            let v = match op {
                AluRiOp::Movi => Val::Const(imm.cast_unsigned()),
                AluRiOp::Movhi => Val::Const(imm.cast_unsigned() << 16),
                AluRiOp::Addi => s.get(rd.index()).add(*imm),
            };
            (rd.index(), v)
        }
        AluInsn::Cmov { rd, a, b, .. } => (rd.index(), operand(s, *a).join(operand(s, *b))),
    }
}

/// A store this instruction makes: the address and the number of bytes.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Store {
    pub(crate) at: Val,
    pub(crate) len: u32,
}

fn overlaps(offset: i32, at: i32, len: u32) -> bool {
    offset < at.saturating_add_unsigned(len) && at < offset.saturating_add(4)
}

/// Applies `insn` to `s` and returns its store, if any.
pub(crate) fn apply(s: &mut State, insn: &Insn) -> Option<Store> {
    match insn {
        Insn::Alu(i) => {
            let (rd, v) = alu(s, i);
            s.set(rd, v);
            None
        }
        Insn::Mem(MemInsn::Load { width, rd, ra, off, .. }) => {
            let v = match s.get(ra.index()).add(*off) {
                Val::Sp(k) if *width == Width::Word => s.slots.get(&k).copied().unwrap_or_default(),
                _ => Val::Unknown,
            };
            s.set(rd.index(), v);
            None
        }
        Insn::Mem(MemInsn::Store { width, ra, off, rb, .. }) => {
            let store = Store { at: s.get(ra.index()).add(*off), len: width.bytes() as u32 };
            if let Val::Sp(k) = store.at {
                s.slots.retain(|o, _| !overlaps(*o, k, store.len));
                if *width == Width::Word {
                    s.slots.insert(k, s.get(rb.index()));
                }
            }
            Some(store)
        }
        _ => {
            let used = reg_use(insn);
            let store =
                used.mem.filter(|m| m.write).map(|m| Store { at: s.get(usize::from(m.base)).add(m.off), len: m.len });
            // Multi-word and stack forms: what they write is not followed, except the stack pointer of push and pop.
            let name = insn.mnemonic();
            for r in used.writes {
                let v = match (name.as_str(), r) {
                    ("bt.push", 1) => s.get(1).add(-4),
                    ("bt.pop", 1) => s.get(1).add(4),
                    _ => Val::Unknown,
                };
                s.set(usize::from(r), v);
            }
            if let Some(Store { at: Val::Sp(k), len }) = store {
                s.slots.retain(|o, _| !overlaps(*o, k, len));
            }
            store
        }
    }
}
