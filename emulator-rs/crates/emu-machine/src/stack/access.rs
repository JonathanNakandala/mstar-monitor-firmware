//! The rules for the loads and stores of one instruction.

use super::monitor::Monitor;
use super::report::Kind;
use emu_aeon_decode::{Insn, MemInsn};

/// The vendor compiler's flag `-mredzone-size=4`: a stock function may touch this many bytes below r1.
const RED_ZONE: u32 = 4;

/// The registers of a store: `(base, source)`.
fn store_regs(insn: &Insn) -> Option<(usize, usize)> {
    match insn {
        Insn::Mem(MemInsn::Store { ra, rb, .. }) => Some((ra.index(), rb.index())),
        _ => None,
    }
}

impl Monitor {
    /// Judges the accesses collected while the instruction at `pc` ran with r1 = `sp`.
    pub(crate) fn accesses(&mut self, insn: &Insn, pc: u32, sp: u32) {
        if self.pending.is_empty() {
            return;
        }
        let pending = std::mem::take(&mut self.pending);
        if let Some(g) = self.region() {
            let (low, high, exclusive) = (g.low, g.high, g.exclusive);
            for &(write, addr, size) in &pending {
                if addr < low || addr >= high {
                    continue;
                }
                if addr < sp {
                    if exclusive {
                        self.below(write, pc, addr, sp);
                    }
                } else if write {
                    self.store(insn, pc, sp, addr, size);
                } else if self.cells.reads_fresh(addr, size) {
                    let violation = self.in_range(pc);
                    self.findings.add(Kind::ReadBeforeWrite, violation, pc, addr, sp, 0);
                }
                if write {
                    self.cells.write(addr, size);
                }
            }
        }
        self.pending = pending;
        self.pending.clear();
    }

    fn below(&mut self, write: bool, pc: u32, addr: u32, sp: u32) {
        let distance = sp - addr;
        if !write {
            self.findings.add(Kind::ReadBelowSp, false, pc, addr, sp, distance);
        } else if distance <= RED_ZONE && !self.in_range(pc) {
            self.findings.add(Kind::RedZoneWrite, false, pc, addr, sp, distance);
        } else {
            self.findings.add(Kind::WriteBelowSp, true, pc, addr, sp, distance);
        }
    }

    /// A store at or above r1.
    fn store(&mut self, insn: &Insn, pc: u32, sp: u32, addr: u32, size: u8) {
        let inside = self.in_range(pc);
        let regs = store_regs(insn);
        let Some(&mut frame) = self.top() else { return };
        if let Some((slot, saved_at)) = self.cells.saved_under(addr, size)
            && saved_at != pc
        {
            self.findings.add(Kind::ClobberedSave, true, pc, slot, sp, saved_at);
        }
        if inside && addr >= frame.sp {
            let by_sp = regs.is_some_and(|(base, _)| base == 1);
            let kind = if by_sp { Kind::CallerFrame } else { Kind::CallerByPointer };
            self.findings.add(kind, by_sp, pc, addr, sp, addr - frame.sp);
        }
        // a prologue save: an unchanged callee-saved register or r9, stored through r1 into the own frame
        if let Some((1, source)) = regs
            && size == 4
            && (9..23).contains(&source)
            && frame.written & (1 << source) == 0
            && addr < frame.sp
            && self.cells.saved_under(addr, size).is_none()
        {
            self.cells.save(addr, pc);
        }
    }
}
