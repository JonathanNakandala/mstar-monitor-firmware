//! The register values that are known on one path through the code.

use emu_aeon_decode::{AluImmOp, AluInsn, AluOp, AluRiOp, AluRrOp, Insn, reg_use};

use crate::RefKind;

/// Registers a called function gives back unchanged (`compiler/targets/cores/aeon-r2.json`), and the stack pointer.
const KEPT: std::ops::RangeInclusive<usize> = 10..=22;
/// Values below this are numbers, not addresses.
const LOWEST_ADDRESS: u32 = 0x1_0000;

/// Known register values, and the last address that was built (for jump tables).
#[derive(Clone, Default)]
pub(crate) struct Regs {
    values: [Option<u32>; 32],
    pub(crate) last_built: Option<u32>,
    /// Read r0 as zero (the interrupt search follows numbers, not only addresses).
    zero: bool,
}

impl Regs {
    /// Values in which r0 counts as zero.
    pub(crate) fn with_zero() -> Self {
        Self { zero: true, ..Self::default() }
    }

    pub(crate) fn get(&self, r: usize) -> Option<u32> {
        if r == 0 { self.zero.then_some(0) } else { self.values.get(r).copied().flatten() }
    }

    fn set(&mut self, r: usize, value: Option<u32>) {
        if let Some(slot) = self.values.get_mut(r) {
            *slot = value;
        }
    }

    /// What is still known after a call.
    pub(crate) fn after_call(&mut self) {
        for (r, slot) in self.values.iter_mut().enumerate() {
            if !KEPT.contains(&r) {
                *slot = None;
            }
        }
    }

    /// Executes `insn` on the known values and returns the address it builds, reads or writes.
    pub(crate) fn step(&mut self, insn: &Insn) -> Option<(RefKind, u32)> {
        let used = reg_use(insn);
        let access = used.mem.and_then(|m| {
            let kind = if m.write { RefKind::Write } else { RefKind::Read };
            Some((kind, self.get(usize::from(m.base))?.wrapping_add_signed(m.off)))
        });
        let built = self.result(insn);
        for r in used.writes {
            self.set(usize::from(r), None);
        }
        let mut found = access;
        if let Some((rd, value, whole)) = built {
            self.set(rd, Some(value));
            if whole && value >= LOWEST_ADDRESS {
                self.last_built = Some(value);
                found = Some((RefKind::Built, value));
            }
        }
        found.filter(|f| f.1 >= LOWEST_ADDRESS)
    }

    /// `(register, value, a whole address)` if the result of `insn` is known. The upper half alone is not a whole address.
    fn result(&self, insn: &Insn) -> Option<(usize, u32, bool)> {
        let Insn::Alu(alu) = insn else { return None };
        match alu {
            AluInsn::Ri { op: AluRiOp::Movhi, rd, imm, .. } => Some((rd.index(), (*imm as u32) << 16, false)),
            AluInsn::Ri { op: AluRiOp::Movi, rd, imm, .. } => Some((rd.index(), *imm as u32, false)),
            AluInsn::Ri { op: AluRiOp::Addi, rd, imm, .. } => {
                Some((rd.index(), self.get(rd.index())?.wrapping_add_signed(*imm), true))
            }
            AluInsn::Rri { op, rd, ra, imm, .. } => {
                let a = self.get(ra.index())?;
                let value = match op {
                    AluImmOp::Addi => a.wrapping_add_signed(*imm),
                    AluImmOp::Ori => a | *imm as u32,
                    _ => return None,
                };
                Some((rd.index(), value, true))
            }
            AluInsn::Rr { op: AluRrOp::Mov, rd, ra, .. } => Some((rd.index(), self.get(ra.index())?, false)),
            AluInsn::Rrr { op: AluOp::Or, rd, ra, rb, .. } if ra == rb => {
                Some((rd.index(), self.get(ra.index())?, false))
            }
            _ => None,
        }
    }
}
