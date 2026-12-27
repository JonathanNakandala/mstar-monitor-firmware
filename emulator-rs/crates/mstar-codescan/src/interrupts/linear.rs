//! Reads one function from its first instruction straight down and notes what matters to the interrupt search.

use emu_aeon_decode::{AluImmOp, AluInsn, AluOp, AluRiOp, AluRrOp, Insn, MemInsn, SprInsn, SysInsn, SysOp, reg_use};
use emu_core::Width;

use super::App;
use crate::program::{Flow, flow};
use crate::state::Regs;

/// Most instructions read in one function.
const LONGEST: usize = 600;
/// Constants below this are not taken for tables.
const LOWEST_TABLE: u32 = 0x1_0000;

/// A call or a jump, with what is known about the first two arguments.
#[derive(Clone, Copy, Debug)]
pub(crate) struct CallSite {
    pub(crate) at: usize,
    /// Offset of the target.
    pub(crate) to: usize,
    pub(crate) r3: Option<u32>,
    pub(crate) r4: Option<u32>,
    /// True if neither r3 nor r4 was written since the function began: they are passed on.
    pub(crate) passed_on: bool,
}

/// A store of a word.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Store {
    pub(crate) address: Option<u32>,
    /// The constant from which the address was built, by adding an index.
    pub(crate) table: Option<u32>,
    pub(crate) value: Option<u32>,
    /// True if the value is the second argument, unchanged.
    pub(crate) second_argument: bool,
}

/// What a function does.
#[derive(Clone, Debug, Default)]
pub(crate) struct Facts {
    pub(crate) spr_read: Vec<u32>,
    pub(crate) spr_written: Vec<u32>,
    /// Words that are loaded, raised by one and stored, before any branch: counted on every call.
    pub(crate) counted: Vec<u32>,
    pub(crate) calls: Vec<CallSite>,
    /// The constant whose entries are loaded and called.
    pub(crate) calls_table: Option<u32>,
    pub(crate) stores: Vec<Store>,
}

#[derive(Default)]
struct State {
    regs: Regs,
    /// The word a register was loaded from, and whether one was added since.
    loaded: [Option<(u32, bool)>; 32],
    /// The constant a register's value was built from.
    from: [Option<u32>; 32],
    /// The constant from whose entries a register was loaded.
    entry: [Option<u32>; 32],
    written: u32,
    branched: bool,
}

impl State {
    fn new() -> Self {
        Self { regs: Regs::with_zero(), ..Self::default() }
    }

    fn step(&mut self, insn: &Insn, facts: &mut Facts) {
        let used = reg_use(insn);
        self.note_spr(insn, facts);
        let access = used.mem.map(|m| {
            let base = usize::from(m.base);
            (self.regs.get(base).map(|v| v.wrapping_add_signed(m.off)), self.from.get(base).copied().flatten())
        });
        let (mut loaded, mut from, mut entry) = (None, None, None);
        match insn {
            Insn::Mem(MemInsn::Load { width: Width::Word, .. }) => {
                if let Some((address, table)) = access {
                    loaded = address.map(|a| (a, false));
                    entry = table;
                }
            }
            Insn::Mem(MemInsn::Store { width: Width::Word, ra, rb, .. }) if ra.index() != 1 => {
                let (address, table) = access.unwrap_or_default();
                let r = rb.index();
                if let (Some(to), Some((of, true))) = (address, self.loaded.get(r).copied().flatten())
                    && to == of
                    && !self.branched
                {
                    facts.counted.push(to);
                }
                let second_argument = r == 4 && self.written & (1 << 4) == 0;
                facts.stores.push(Store { address, table, value: self.regs.get(r), second_argument });
            }
            Insn::Alu(AluInsn::Ri { op: AluRiOp::Addi, rd, imm: 1, .. }) => {
                loaded = self.loaded.get(rd.index()).copied().flatten().map(|l| (l.0, true));
            }
            Insn::Alu(AluInsn::Rri { op: AluImmOp::Addi, ra, imm: 1, .. }) => {
                loaded = self.loaded.get(ra.index()).copied().flatten().map(|l| (l.0, true));
            }
            Insn::Alu(AluInsn::Rr { op: AluRrOp::Add, rd, ra, .. }) => {
                from = self.either(rd.index(), ra.index());
            }
            Insn::Alu(AluInsn::Rrr { op: AluOp::Add, ra, rb, .. }) => {
                from = self.either(ra.index(), rb.index());
            }
            _ => {}
        }
        self.regs.step(insn);
        for r in used.writes {
            let r = usize::from(r);
            self.written |= 1 << r;
            let built = self.regs.get(r).filter(|v| *v >= LOWEST_TABLE);
            if let Some(slot) = self.loaded.get_mut(r) {
                *slot = loaded;
            }
            if let Some(slot) = self.from.get_mut(r) {
                *slot = from.or(built);
            }
            if let Some(slot) = self.entry.get_mut(r) {
                *slot = entry;
            }
        }
    }

    /// A read or write of a special register whose number is known.
    fn note_spr(&self, insn: &Insn, facts: &mut Facts) {
        let number = |ra: usize, spr: u16| self.regs.get(ra).map(|a| a | u32::from(spr));
        match insn {
            Insn::Spr(SprInsn::Mfspr { ra, spr, .. }) => facts.spr_read.extend(number(ra.index(), spr.0)),
            Insn::Spr(SprInsn::Mtspr { ra, spr, .. }) => facts.spr_written.extend(number(ra.index(), spr.0)),
            _ => {}
        }
    }

    fn either(&self, a: usize, b: usize) -> Option<u32> {
        let of = |r: usize| self.from.get(r).copied().flatten();
        of(a).or_else(|| of(b))
    }

    fn call(&mut self, at: usize, to: usize, facts: &mut Facts) {
        let passed_on = self.written & (1 << 3 | 1 << 4) == 0;
        facts.calls.push(CallSite { at, to, r3: self.regs.get(3), r4: self.regs.get(4), passed_on });
    }

    fn after_call(&mut self) {
        self.regs.after_call();
        // r10 to r22 keep their values over a call.
        for r in (0..32).filter(|r| !(10..=22).contains(r)) {
            self.written |= 1 << r;
            if let (Some(l), Some(f), Some(e)) = (self.loaded.get_mut(r), self.from.get_mut(r), self.entry.get_mut(r)) {
                (*l, *f, *e) = (None, None, None);
            }
        }
    }
}

/// The function at offset `start`, up to its first return or jump. With `until`, on over returns and jumps up to the
/// call at that offset, forgetting what was known at each (the next code is reached from elsewhere).
pub(crate) fn read(app: &App, start: usize, until: Option<usize>) -> Facts {
    let mut facts = Facts::default();
    let mut state = State::new();
    let mut at = start;
    for _ in 0..LONGEST {
        if until.is_some_and(|u| at > u) {
            break;
        }
        let Some((insn, len)) = app.program.insn(at) else { break };
        state.step(&insn, &mut facts);
        let ends = match flow(&insn) {
            Flow::Next => false,
            Flow::Branch(_) => {
                state.branched = true;
                false
            }
            Flow::Call(to) => {
                state.call(at, to as usize, &mut facts);
                state.after_call();
                false
            }
            Flow::CallReg => {
                if let Insn::Branch(emu_aeon_decode::BranchInsn::JumpReg { ra, .. }) = &insn {
                    facts.calls_table = facts.calls_table.or(state.entry.get(ra.index()).copied().flatten());
                }
                state.after_call();
                false
            }
            Flow::Jump(to) => {
                state.call(at, to as usize, &mut facts);
                true
            }
            Flow::JumpReg | Flow::Return => true,
        };
        if ends || matches!(insn, Insn::Sys(SysInsn::Op(SysOp::Rfe))) {
            if until.is_none() {
                break;
            }
            state = State::new();
            state.written = u32::MAX;
        }
        at += len;
    }
    facts
}
