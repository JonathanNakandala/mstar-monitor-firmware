//! Which general registers an instruction reads and writes, and the memory it touches (the ABI monitor of
//! `emu bare --abi-check`).
//!
//! Derived from the typed operands of the decoder, so it needs no second table. Instructions the decoder only knows as
//! [`Insn::Ext`] are covered where the executor gives them semantics (`bt.push`, `bt.pop`, `bn.msw`, `bn.mlwz`,
//! `bg.divl`, `bg.divlr`); any other extension form is read as "first register operand written, every other register
//! operand read" [I], which is right for the three-operand forms and conservative otherwise.

use crate::groups::{AluInsn, BranchInsn, CacheInsn, CmpInsn, MemInsn, SprInsn, Src};
use crate::insn::Insn;
use crate::operand::Operand;

/// What one instruction does to the register file.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct RegUse {
    /// Registers whose value the instruction uses (including an address base and an accumulating destination).
    pub reads: Vec<u8>,
    /// Registers the instruction overwrites (`jal`/`jalr` write r9).
    pub writes: Vec<u8>,
    /// The data access, if the instruction has exactly one.
    pub mem: Option<MemUse>,
}

/// One data access, as base register, displacement and size.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MemUse {
    /// Base register; the address is the register value plus `off`.
    pub base: u8,
    /// Byte displacement from the base value.
    pub off: i32,
    /// Bytes touched.
    pub len: u32,
    /// True for a store.
    pub write: bool,
}

fn src(s: Src, v: &mut Vec<u8>) {
    if let Src::Reg(r) = s {
        v.push(r.index() as u8);
    }
}

fn alu(i: &AluInsn) -> RegUse {
    let (mut reads, mut writes) = (Vec::new(), Vec::new());
    match i {
        AluInsn::Rrr { rd, ra, rb, .. } => {
            reads.extend([ra.index() as u8, rb.index() as u8]);
            writes.push(rd.index() as u8);
        }
        AluInsn::Rri { rd, ra, .. } => {
            reads.push(ra.index() as u8);
            writes.push(rd.index() as u8);
        }
        AluInsn::Rr { op, rd, ra, .. } => {
            if op.name() == "add" {
                reads.push(rd.index() as u8);
            }
            reads.push(ra.index() as u8);
            writes.push(rd.index() as u8);
        }
        AluInsn::Ri { op, rd, .. } => {
            if op.name() == "addi" {
                reads.push(rd.index() as u8);
            }
            writes.push(rd.index() as u8);
        }
        AluInsn::Cmov { rd, a, b, .. } => {
            src(*a, &mut reads);
            src(*b, &mut reads);
            writes.push(rd.index() as u8);
        }
    }
    RegUse { reads, writes, mem: None }
}

fn mem(i: &MemInsn) -> RegUse {
    match i {
        MemInsn::Load { width, rd, ra, off, .. } => RegUse {
            reads: vec![ra.index() as u8],
            writes: vec![rd.index() as u8],
            mem: Some(MemUse { base: ra.index() as u8, off: *off, len: width.bytes() as u32, write: false }),
        },
        MemInsn::Store { width, ra, off, rb, .. } => RegUse {
            reads: vec![ra.index() as u8, rb.index() as u8],
            writes: Vec::new(),
            mem: Some(MemUse { base: ra.index() as u8, off: *off, len: width.bytes() as u32, write: true }),
        },
        MemInsn::Pclwz { ra, off, .. } => RegUse {
            reads: vec![ra.index() as u8],
            writes: Vec::new(),
            mem: Some(MemUse { base: ra.index() as u8, off: *off, len: 4, write: false }),
        },
    }
}

fn branch(i: &BranchInsn) -> RegUse {
    let (reads, link) = match i {
        BranchInsn::Jump { link, .. } => (Vec::new(), *link),
        BranchInsn::JumpReg { link, ra, .. } => (vec![ra.index() as u8], *link),
        BranchInsn::Flag { .. } => (Vec::new(), false),
        BranchInsn::CondRr { ra, rb, .. } => (vec![ra.index() as u8, rb.index() as u8], false),
        BranchInsn::CondRi { ra, .. } => (vec![ra.index() as u8], false),
    };
    RegUse { reads, writes: if link { vec![9] } else { Vec::new() }, mem: None }
}

fn ext(name: &str, ops: &[Operand]) -> RegUse {
    let n = |r: &emu_core::Reg| r.index() as u8;
    match (name, ops) {
        ("bt.push", [Operand::Reg(s)]) => RegUse {
            reads: vec![n(s), 1],
            writes: vec![1],
            mem: Some(MemUse { base: 1, off: -4, len: 4, write: true }),
        },
        ("bt.pop", [Operand::Reg(d)]) => RegUse {
            reads: vec![1],
            writes: vec![n(d), 1],
            mem: Some(MemUse { base: 1, off: 0, len: 4, write: false }),
        },
        ("bn.msw", [Operand::Mem { off, base }, Operand::Reg(first), Operand::Imm(extra)]) => {
            let count = (*extra as u32).saturating_add(2);
            let mut reads = vec![n(base)];
            reads.extend((0..count).map(|i| ((usize::from(n(first)) + i as usize) & 31) as u8));
            RegUse {
                reads,
                writes: Vec::new(),
                mem: Some(MemUse { base: n(base), off: *off, len: 4 * count, write: true }),
            }
        }
        ("bn.mlwz", [Operand::Reg(first), Operand::Mem { off, base }, Operand::Imm(extra)]) => {
            let count = (*extra as u32).saturating_add(2);
            let writes = (0..count).map(|i| ((usize::from(n(first)) + i as usize) & 31) as u8).collect();
            RegUse {
                reads: vec![n(base)],
                writes,
                mem: Some(MemUse { base: n(base), off: *off, len: 4 * count, write: false }),
            }
        }
        _ => {
            let (mut reads, mut writes) = (Vec::new(), Vec::new());
            for (k, o) in ops.iter().enumerate() {
                match o {
                    Operand::Reg(r) if k == 0 => writes.push(n(r)),
                    Operand::Reg(r) | Operand::Mem { base: r, .. } => reads.push(n(r)),
                    _ => {}
                }
            }
            RegUse { reads, writes, mem: None }
        }
    }
}

/// The register use of `insn`.
#[must_use]
pub fn reg_use(insn: &Insn) -> RegUse {
    match insn {
        Insn::Alu(i) => alu(i),
        Insn::Mem(i) => mem(i),
        Insn::Branch(i) => branch(i),
        Insn::Spr(SprInsn::Mfspr { rd, ra, .. }) => {
            RegUse { reads: vec![ra.index() as u8], writes: vec![rd.index() as u8], mem: None }
        }
        Insn::Spr(SprInsn::Mfspr1 { rd, .. }) => RegUse { writes: vec![rd.index() as u8], ..RegUse::default() },
        Insn::Spr(SprInsn::Mtspr1 { rb, .. }) => RegUse { reads: vec![rb.index() as u8], ..RegUse::default() },
        Insn::Cmp(CmpInsn::Rr { ra, rb, .. }) | Insn::Spr(SprInsn::Mtspr { ra, rb, .. }) => {
            RegUse { reads: vec![ra.index() as u8, rb.index() as u8], ..RegUse::default() }
        }
        Insn::Cmp(CmpInsn::Ri { ra, .. } | CmpInsn::Fixed { ra, .. })
        | Insn::Cache(CacheInsn::Range { ra, .. } | CacheInsn::Line { ra, .. }) => {
            RegUse { reads: vec![ra.index() as u8], ..RegUse::default() }
        }
        Insn::Ext(e) => ext(e.name(), e.operands()),
        _ => RegUse::default(),
    }
}
