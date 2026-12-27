//! The state machine: which stack r1 is on, the calls made on it, interrupt nesting, and the depth reached.

use super::calls::{Context, Frame};
use super::cells::Cells;
use super::report::{Findings, FunctionUse, Kind, StackReport, Usage};
use super::{StackConfig, StackRegion};
use emu_aeon_decode::{AluInsn, AluRiOp, Insn, reg_use};
use std::collections::BTreeMap;

/// Exception vectors of the application: `0x200000 + n * 0x100`; n = 1 is the entry of the boot prefix.
const VECTORS: std::ops::RangeInclusive<u32> = 0x0020_0200..=0x0020_0f00;
/// A fall of r1 this far below a stack is an overflow of it; farther away it is another stack.
const OVERFLOW_REACH: u32 = 0x1_0000;

pub(crate) struct Monitor {
    pub(crate) config: StackConfig,
    /// Registers after the last instruction seen.
    pub(crate) r: [u32; 32],
    /// The stack r1 is on.
    pub(crate) current: Option<usize>,
    pub(crate) armed: Vec<bool>,
    pub(crate) contexts: Vec<Context>,
    /// Loads and stores of the instruction running now: `(write, address, size)`.
    pub(crate) pending: Vec<(bool, u32, u8)>,
    pub(crate) cells: Cells,
    pub(crate) findings: Findings,
    pub(crate) usage: Usage,
    pub(crate) functions: BTreeMap<u32, FunctionUse>,
    instructions: u64,
}

fn root(sp: u32) -> Context {
    Context { frames: vec![Frame::new(0, sp)], resume: [0; 32] }
}

impl Monitor {
    pub(crate) fn new(config: StackConfig, r: &[u32; 32]) -> Self {
        let sp = r[1];
        let armed: Vec<bool> =
            config.regions.iter().map(|g| g.arm_pc.is_none() || (g.low..=g.high).contains(&sp)).collect();
        let mut m = Self {
            config,
            r: *r,
            current: None,
            armed,
            contexts: vec![root(sp)],
            pending: Vec::new(),
            cells: Cells::default(),
            findings: Findings::default(),
            usage: Usage::default(),
            functions: BTreeMap::new(),
            instructions: 0,
        };
        m.current = m.region_of(sp);
        if let Some(high) = m.region().map(|g| g.high) {
            m.contexts = vec![root(high)];
        }
        m
    }

    pub(crate) fn region(&self) -> Option<&StackRegion> {
        self.current.and_then(|i| self.config.regions.get(i))
    }

    fn region_of(&self, sp: u32) -> Option<usize> {
        let armed = self.armed.iter();
        self.config.regions.iter().zip(armed).position(|(g, on)| *on && (g.low..=g.high).contains(&sp))
    }

    pub(crate) fn in_range(&self, pc: u32) -> bool {
        self.config.ranges.iter().any(|(lo, hi)| (*lo..*hi).contains(&pc))
    }

    pub(crate) fn interrupted(&self) -> bool {
        self.contexts.len() > 1
    }

    pub(crate) fn access(&mut self, write: bool, addr: u32, size: u8) {
        self.pending.push((write, addr, size));
    }

    /// The nested tick delivery starts or ends.
    pub(crate) fn tick(&mut self, on: bool) {
        self.pending.clear();
        if on {
            // as `Machine::tick`: the handler runs below a gap that stands for the exception frame
            let sp = self.r[1].wrapping_sub(0x100) & 0xFFFF_FFFC;
            self.enter(sp);
            self.usage.stub = self.config.stub_frame;
            self.r[1] = sp;
        } else {
            self.leave();
        }
    }

    fn enter(&mut self, sp: u32) {
        let mut c = root(sp);
        c.resume = self.r;
        self.contexts.push(c);
        self.usage.interrupts += 1;
    }

    pub(crate) fn leave(&mut self) {
        if !self.interrupted() {
            return;
        }
        while self.top().is_some() && self.pop() {}
        if let Some(c) = self.contexts.pop() {
            if let Some(f) = c.frames.first() {
                self.note_function(*f);
            }
            self.r = c.resume;
            let low = self.region().map(|g| g.low);
            if let Some(low) = low {
                self.cells.release(low, self.r[1]);
            }
        }
    }

    /// A snapshot was put back and left the registers `r`: the calls in flight are gone, the maxima and findings stay,
    /// and the stack is the one the restored r1 is on. (An r1 of 0 here made the next interrupt's stack pointer wrap
    /// and reported a combined overflow of almost 4 GiB.)
    pub(crate) fn restored(&mut self, r: &[u32; 32]) {
        self.pending.clear();
        self.cells.clear();
        self.r = *r;
        let sp = r[1];
        for (g, on) in self.config.regions.iter().zip(&mut self.armed) {
            *on |= (g.low..=g.high).contains(&sp);
        }
        self.current = self.region_of(sp);
        let base = self.region().map_or(sp, |g| g.high);
        self.contexts = vec![root(base)];
        self.depth(sp);
    }

    /// One completed instruction with the registers it left.
    pub(crate) fn insn(&mut self, insn: &Insn, pc: u32, r: &[u32; 32]) {
        self.instructions += 1;
        let before = self.r[1];
        if VECTORS.contains(&pc) && pc.trailing_zeros() >= 8 {
            self.enter(before);
        }
        self.returns(pc, before);
        let inside = self.in_range(pc);
        if let Some(f) = self.top() {
            if f.target == 0 {
                f.target = pc;
            }
            if inside {
                f.ranged.get_or_insert(pc);
            }
        }
        self.accesses(insn, pc, before);
        let changed = reg_use(insn).writes.iter().fold(0u32, |m, i| m | 1 << (i & 31));
        self.r = *r;
        // the first half of loading a constant into r1 is not a stack pointer yet
        if matches!(insn, Insn::Alu(AluInsn::Ri { op: AluRiOp::Movhi, rd, .. }) if rd.index() == 1) {
            self.r[1] = before;
            return;
        }
        if r[1] != before || self.instructions == 1 {
            self.moved(pc, before, r[1]);
        }
        if let Some(f) = self.top() {
            f.written |= changed;
            f.low = f.low.min(r[1]);
            if inside {
                f.own_low = f.own_low.min(r[1]);
            }
        }
        self.control(insn, r);
    }

    /// r1 changed (or this is the first instruction): find its stack, check it, record the depth.
    fn moved(&mut self, pc: u32, old: u32, new: u32) {
        let was = self.current;
        let armed_now = self.config.regions.iter().position(|g| g.arm_pc == Some(pc));
        if let Some(i) = armed_now {
            self.arm(i, new);
        } else if let Some(i) = self.region_of(new) {
            if self.current != Some(i) {
                self.current = Some(i);
                if !self.interrupted() {
                    let high = self.config.regions.get(i).map_or(new, |g| g.high);
                    self.contexts = vec![root(high)];
                }
            }
        } else if let Some(g) = self.region().cloned() {
            if g.exclusive {
                let below = g.low.wrapping_sub(new);
                let kind = if new < g.low && below <= OVERFLOW_REACH { Kind::Overflow } else { Kind::LeftStack };
                self.findings.add(kind, true, pc, new, new, 0);
            } else {
                self.current = None;
            }
        }
        if new & 3 != 0 && self.region().is_some() {
            self.findings.add(Kind::MisalignedSp, true, pc, new, new, 0);
        }
        if new < old && was == self.current {
            self.cells.allocate(new, old);
        } else if let Some(low) = self.region().map(|g| g.low) {
            self.cells.release(low, new);
        }
        self.depth(new);
    }

    fn arm(&mut self, i: usize, sp: u32) {
        let Some(g) = self.config.regions.get_mut(i) else { return };
        let size = g.high - g.low;
        (g.high, g.low) = (sp, sp.saturating_sub(size));
        if let Some(on) = self.armed.get_mut(i) {
            *on = true;
        }
        self.current = Some(i);
        self.cells.clear();
        if !self.interrupted() {
            self.contexts = vec![root(sp)];
        }
    }

    fn depth(&mut self, sp: u32) {
        let Some(c) = self.contexts.last() else { return };
        let base = c.frames.first().map_or(sp, |f| f.sp);
        let chain = || c.frames.iter().skip(1).map(|f| (f.target, f.sp)).collect::<Vec<_>>();
        if self.contexts.len() > 1 {
            self.usage.interrupt(base.saturating_sub(sp), sp, chain);
        } else if let Some(g) = self.region() {
            let (name, high, bounds) = (g.name.clone(), g.high, g.exclusive.then_some((g.low, g.high)));
            self.usage.main_line(&name, (Some(high), bounds), sp, chain);
        } else if sp != 0 {
            self.usage.main_line("outside the known stacks", (None, None), sp, chain);
        }
    }

    pub(crate) fn report(&mut self) -> StackReport {
        let mut functions = self.functions.clone();
        for f in self.live_frames() {
            if let Some(entry) = f.ranged {
                let e = functions.entry(entry).or_insert(FunctionUse { entry, ..FunctionUse::default() });
                e.calls += 1;
                e.frame = e.frame.max(f.sp.saturating_sub(f.own_low));
                e.with_callees = e.with_callees.max(f.sp.saturating_sub(f.low));
            }
        }
        StackReport::build(&self.usage, &self.findings, functions.into_values().collect(), self.instructions)
    }
}
