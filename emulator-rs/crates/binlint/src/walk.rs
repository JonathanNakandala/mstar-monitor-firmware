//! Follows our code from every entry: control flow, calls, frames, and what must hold where it is left.

use crate::callguard::Guard;
use crate::decl::{Kind, Plan, Range};
use crate::flow::{self, Irq};
use crate::input::{Input, Target};
use crate::report::Report;
use crate::step::{Code, apply, decode_at, target};
use crate::value::{State, Val};
use emu_aeon_decode::{BranchInsn, Insn};
use std::collections::{BTreeMap, BTreeSet};

/// How a unit of code is entered.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub(crate) enum Unit {
    Function,
    /// The index of the site's range.
    Site(usize),
}

type Key = (u32, Unit, [Val; 6], bool);

/// What a caller needs to know of a unit: its stack bytes, the saved registers it leaves changed, and what it runs
/// in stock.
#[derive(Clone, Debug, Default)]
pub(crate) struct Summary {
    pub(crate) depth: u32,
    pub(crate) lost: BTreeSet<u8>,
    pub(crate) runs: BTreeSet<u32>,
}

/// The most argument combinations one function is followed with; later calls see unknown arguments.
pub(crate) const CONTEXTS: usize = 64;

pub(crate) struct Walker<'a> {
    pub(crate) input: &'a Input,
    pub(crate) plan: &'a Plan,
    irq: Irq,
    pub(crate) guard: Guard,
    pub(crate) report: Report,
    done: BTreeMap<Key, Summary>,
    /// Registers left changed by the units being followed, innermost last.
    pub(crate) lost: Vec<BTreeSet<u8>>,
    /// Stock functions the units being followed run, innermost last (a hooked address: its stock body).
    pub(crate) runs: Vec<BTreeSet<u32>>,
    /// Entries being followed, outermost first.
    pub(crate) active: Vec<u32>,
    /// Where in `active` the second level of a declared re-entry starts.
    pub(crate) second: Option<usize>,
    pub(crate) contexts: BTreeMap<u32, usize>,
    /// Every instruction reached: address and length.
    pub(crate) reached: BTreeMap<u32, usize>,
    /// Branch targets seen per site.
    pub(crate) targets: BTreeMap<usize, BTreeSet<u32>>,
    pub(crate) stock_calls: BTreeSet<u32>,
    /// The call `lint.body_call` declares was reached (`bodycall.rs`).
    pub(crate) body_call_seen: bool,
}

/// Where control goes from our code.
enum Edge {
    Stay(u32),
    Call(u32),
}

impl<'a> Walker<'a> {
    pub(crate) fn new(input: &'a Input, plan: &'a Plan, irq: Irq, mut report: Report) -> Self {
        let guard = Guard::new(&mut report);
        guard.image(input, &mut report);
        Self {
            input,
            plan,
            irq,
            guard,
            report,
            done: BTreeMap::new(),
            lost: Vec::new(),
            runs: Vec::new(),
            active: Vec::new(),
            second: None,
            contexts: BTreeMap::new(),
            reached: BTreeMap::new(),
            targets: BTreeMap::new(),
            stock_calls: BTreeSet::new(),
            body_call_seen: false,
        }
    }

    fn image(&self) -> Code<'_> {
        match (&self.plan.module, &self.input.target) {
            (Some((load, body)), _) => Code { base: *load, bytes: body },
            (None, Target::Patched(p)) => Code { base: self.input.base, bytes: p },
            (None, Target::Module(_) | Target::Slot(_)) => Code { base: 0, bytes: &[] },
        }
    }

    pub(crate) fn range_at(&self, pc: u32) -> Option<&Range> {
        self.plan.ranges.iter().find(|r| r.kind != Kind::Data && (r.start..r.end).contains(&pc))
    }

    pub(crate) fn ours(&self, pc: u32) -> bool {
        (self.plan.own.0..self.plan.own.1).contains(&pc) || self.range_at(pc).is_some()
    }

    pub(crate) fn hooked(&self, pc: u32) -> bool {
        self.plan.ranges.iter().any(|r| r.kind == Kind::Function && r.start == pc)
    }

    /// Returns the stack bytes the unit needs, counted from its entry stack pointer.
    pub(crate) fn unit(&mut self, entry: u32, unit: Unit, args: [Val; 6]) -> Summary {
        // What the second level of a re-entry finds is cut off there, so it is remembered apart.
        let key = (entry, unit, args, self.second.is_some());
        if let Some(d) = self.done.get(&key) {
            return d.clone();
        }
        self.active.push(entry);
        self.lost.push(BTreeSet::new());
        self.runs.push(BTreeSet::new());
        let mut first = State::entry();
        for (r, v) in (3..9).zip(args) {
            if v != Val::Unknown {
                first.set(r, v);
            }
        }
        let mut states = BTreeMap::from([(entry, first)]);
        let mut work = vec![entry];
        let mut depth = 0u32;
        while let Some(pc) = work.pop() {
            let Some(mut s) = states.get(&pc).cloned() else { continue };
            for edge in self.step(pc, &mut s, unit, &mut depth) {
                let to = match edge {
                    Edge::Stay(to) => to,
                    Edge::Call(to) => {
                        depth = depth.max(below(&s).saturating_add(self.call(pc, to, &s).depth));
                        continue;
                    }
                };
                if let Some(old) = states.get_mut(&to) {
                    if old.join(&s) {
                        work.push(to);
                    }
                } else {
                    states.insert(to, s.clone());
                    work.push(to);
                }
            }
        }
        self.active.pop();
        let lost = self.lost.pop().unwrap_or_default();
        let summary = Summary { depth, lost, runs: self.runs.pop().unwrap_or_default() };
        self.done.insert(key, summary.clone());
        summary
    }

    /// One instruction: applies it to `s` and says where control goes. Calls come first in the list.
    fn step(&mut self, pc: u32, s: &mut State, unit: Unit, depth: &mut u32) -> Vec<Edge> {
        let Some((insn, n)) = decode_at(&self.image(), pc) else {
            self.report.fail("decode", format!("{pc:#x}: runs past the end of the code"));
            return Vec::new();
        };
        if matches!(insn, Insn::Unknown { .. }) {
            self.report.fail("decode", format!("{pc:#x}: not an instruction"));
            return Vec::new();
        }
        let next = pc + n as u32;
        if let Some(r) = self.range_at(pc)
            && next > r.end
        {
            let end = r.end;
            self.report.fail("decode", format!("{pc:#x}: instruction runs past the replaced range (ends {end:#x})"));
        }
        self.reached.insert(pc, n);
        flow::instruction(self.input, self.plan, &self.irq, s, pc, &insn, &mut self.report);
        self.guard.load(pc, s, &insn, &mut self.report);
        let sp = match s.get(1) {
            Val::Sp(k) => k,
            _ => 0,
        };
        if let Some(st) = apply(s, &insn) {
            let reached = &self.reached;
            let code = |a: u32, len: u32| {
                reached.range(a.saturating_sub(3)..a.saturating_add(len)).any(|(&at, &n)| at + n as u32 > a)
            };
            flow::store(self.plan, pc, sp, st, &code, &mut self.report);
            self.guard.store(pc, st.at, st.len, &mut self.report);
        }
        match s.get(1) {
            Val::Sp(k) => *depth = (*depth).max(k.min(0).unsigned_abs()),
            v => self.report.fail("stack", format!("{pc:#x}: variable frame, the stack pointer becomes {v:?}")),
        }
        if let (Unit::Site(i), Some(t)) = (unit, target(&insn)) {
            self.targets.entry(i).or_default().insert(t);
        }
        let mut out = Vec::new();
        match &insn {
            Insn::Branch(b) => self.branch(b, pc, next, s, unit, depth, &mut out),
            _ => self.goto(pc, next, s, unit, false, &mut out),
        }
        out
    }

    #[allow(clippy::too_many_arguments)]
    fn branch(
        &mut self,
        b: &BranchInsn,
        pc: u32,
        next: u32,
        s: &mut State,
        unit: Unit,
        depth: &mut u32,
        out: &mut Vec<Edge>,
    ) {
        match b {
            BranchInsn::Jump { link: false, target, .. } => {
                let hooked = self.hooked(*target) && self.range_at(pc).is_none_or(|r| r.start != *target);
                if hooked || self.plan.redirect(*target).is_some() {
                    out.push(Edge::Call(*target));
                    self.restored(pc, s, unit);
                } else {
                    self.goto(pc, *target, s, unit, true, out);
                }
            }
            BranchInsn::Jump { target, .. } => self.linked(pc, next, Some(*target), s, unit, depth, out),
            BranchInsn::JumpReg { link: true, ra, .. } => {
                let to = match s.get(ra.index()) {
                    Val::Const(t) => Some(t),
                    held => {
                        self.unknown_call(pc, held);
                        None
                    }
                };
                self.linked(pc, next, to, s, unit, depth, out);
            }
            BranchInsn::JumpReg { ra, .. } => match s.get(ra.index()) {
                Val::Entry(9) if ra.index() == 9 => self.returns(pc, s, unit),
                Val::Const(t) => self.goto(pc, t, s, unit, true, out),
                v => self.report.fail("branches", format!("{pc:#x}: jump through r{} which holds {v:?}", ra.index())),
            },
            BranchInsn::Flag { target, .. } | BranchInsn::CondRr { target, .. } | BranchInsn::CondRi { target, .. } => {
                self.goto(pc, *target, s, unit, false, out);
                self.goto(pc, next, s, unit, false, out);
            }
        }
    }

    fn goto(&mut self, pc: u32, to: u32, s: &State, unit: Unit, jump: bool, out: &mut Vec<Edge>) {
        // A site is left at its end even though the next address may be ours (two adjacent sites).
        let left = matches!(unit, Unit::Site(i) if self.plan.ranges.get(i).is_some_and(|r| to == r.end));
        if self.ours(to) && !left {
            out.push(Edge::Stay(to));
        } else {
            self.leave(pc, to, s, unit, jump);
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn linked(
        &mut self,
        pc: u32,
        next: u32,
        to: Option<u32>,
        s: &mut State,
        unit: Unit,
        depth: &mut u32,
        out: &mut Vec<Edge>,
    ) {
        s.set(9, Val::Const(next));
        // A call whose target the bytes do not give was judged where it was decoded (`unknown_call`).
        if let Some(t) = to {
            let callee = self.call(pc, t, s);
            *depth = (*depth).max(below(s).saturating_add(callee.depth));
            for r in callee.lost {
                s.set(usize::from(r), Val::Unknown);
            }
        }
        for r in (2..10).chain(23..32) {
            s.set(r, Val::Unknown);
        }
        if let Val::Sp(k) = s.get(1) {
            s.slots.retain(|o, _| *o >= k);
        }
        self.goto(pc, next, s, unit, false, out);
    }
}

/// Bytes the stack pointer is below its entry value.
fn below(s: &State) -> u32 {
    match s.get(1) {
        Val::Sp(k) => k.min(0).unsigned_abs(),
        _ => 0,
    }
}
