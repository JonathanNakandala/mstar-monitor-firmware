//! Follows the flow of control from known function starts and collects calls and built addresses on the way.

use std::collections::{BTreeMap, BTreeSet};

use crate::program::{Flow, Program, flow};
use crate::state::Regs;
use crate::{Area, Call, Fit, Pointer, Ref, Scan, Start, StartKind, Text};

/// Unreached bytes between two pieces of code that still count as one code area.
const AREA_GAP: usize = 0x1000;
/// The smallest code area that is reported, in bytes that were reached.
const AREA_MIN: usize = 4;

/// How far before and behind the known code functions are looked for.
const BEYOND: usize = 0x100;
/// How far before a place the last reached instruction may lie.
const LOOK_BACK: usize = 0x1000;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mark {
    Unknown,
    First,
    Rest,
}

/// The state of the search.
pub(crate) struct Walk<'a> {
    pub(crate) program: &'a Program<'a>,
    marks: Vec<Mark>,
    pub(crate) starts: BTreeMap<usize, StartKind>,
    calls: BTreeSet<Call>,
    calls_outside: BTreeSet<usize>,
    calls_closed: BTreeSet<Call>,
    pub(crate) refs: Vec<Ref>,
    /// Addresses that were known when a function jumped to a register: jump tables.
    pub(crate) tables: BTreeSet<u32>,
    queue: Vec<(usize, Regs)>,
}

impl<'a> Walk<'a> {
    pub(crate) fn new(program: &'a Program<'a>) -> Self {
        Self {
            program,
            marks: vec![Mark::Unknown; program.len()],
            starts: BTreeMap::new(),
            calls: BTreeSet::new(),
            calls_outside: BTreeSet::new(),
            calls_closed: BTreeSet::new(),
            refs: Vec::new(),
            tables: BTreeSet::new(),
            queue: Vec::new(),
        }
    }

    /// Reads the whole application as instructions, one after the other, and starts at every place that is called there
    /// and sets up a stack frame. Data read as code gives random targets, which almost never pass that test.
    pub(crate) fn seed_from_calls(&mut self) {
        let mut at = 0;
        while at < self.program.len() {
            let Some((insn, len)) = self.program.insn(at) else {
                at += 1;
                continue;
            };
            if let Flow::Call(target) = flow(&insn)
                && let Some(to) = self.program.inside(target)
                && self.program.sets_up_stack(to)
                && self.program.reads_as_code(to)
            {
                self.start(to, StartKind::Called);
            }
            at += len;
        }
        self.drain();
    }

    /// Notes a function start (the surest kind wins) and queues its code.
    pub(crate) fn start(&mut self, at: usize, kind: StartKind) {
        let known = self.starts.entry(at).or_insert(kind);
        *known = kind.min(*known);
        self.follow(at);
    }

    /// Queues code that is not a function start.
    pub(crate) fn follow(&mut self, at: usize) {
        self.queue.push((at, Regs::default()));
    }

    pub(crate) fn drain(&mut self) {
        while let Some((at, regs)) = self.queue.pop() {
            self.run(at, regs);
        }
    }

    /// One path, until it ends or meets code that was seen.
    fn run(&mut self, mut at: usize, mut regs: Regs) {
        while self.mark(at) == Some(Mark::Unknown) {
            let Some((insn, len)) = self.program.insn(at) else { return };
            for (i, slot) in self.marks.iter_mut().skip(at).take(len).enumerate() {
                *slot = if i == 0 { Mark::First } else { Mark::Rest };
            }
            if let Some((kind, value)) = regs.step(&insn) {
                self.refs.push(Ref { at, value, kind });
            }
            match flow(&insn) {
                Flow::Next => {}
                Flow::Branch(target) => {
                    if let Some(to) = self.program.inside(target) {
                        self.queue.push((to, regs.clone()));
                    } else {
                        self.note_closed(at, target, true);
                    }
                }
                Flow::Call(target) => {
                    self.call(at, target);
                    regs.after_call();
                }
                Flow::CallReg => regs.after_call(),
                Flow::Jump(target) => return self.jump(at, target, regs),
                Flow::JumpReg => {
                    self.tables.extend(regs.last_built);
                    return;
                }
                Flow::Return => return,
            }
            at += len;
        }
    }

    fn call(&mut self, from: usize, target: u32) {
        let Some(to) = self.program.inside(target) else {
            if target as usize >= self.program.len() {
                self.calls_outside.insert(from);
            }
            self.note_closed(from, target, false);
            return;
        };
        if self.mark(to) == Some(Mark::Rest) || self.program.insn(to).is_none() {
            return;
        }
        self.calls.insert(Call { from, to, jump: false });
        self.start(to, StartKind::Called);
    }

    /// A jump to a function that sets up its own frame hands over to it; any other jump stays in the function.
    fn jump(&mut self, from: usize, target: u32, regs: Regs) {
        let Some(to) = self.program.inside(target) else { return self.note_closed(from, target, true) };
        if self.program.sets_up_stack(to) {
            self.start(to, StartKind::Called);
        } else {
            self.queue.push((to, regs));
        }
        self.calls.insert(Call { from, to, jump: true });
    }

    fn note_closed(&mut self, from: usize, target: u32, jump: bool) {
        if let Some(to) = self.program.inside_closed(target) {
            self.calls_closed.insert(Call { from, to, jump });
        }
    }

    fn mark(&self, at: usize) -> Option<Mark> {
        self.marks.get(at).copied()
    }

    /// True if an instruction that was reached begins at `at`.
    pub(crate) fn is_insn(&self, at: usize) -> bool {
        self.mark(at) == Some(Mark::First)
    }

    pub(crate) fn is_free(&self, at: usize) -> bool {
        self.mark(at) == Some(Mark::Unknown)
    }

    /// True if any byte of `[start, end)` was reached as code.
    pub(crate) fn reached_any(&self, start: usize, end: usize) -> bool {
        self.marks.iter().take(end).skip(start).any(|m| *m != Mark::Unknown)
    }

    /// Runs of reached bytes, joined over small gaps.
    pub(crate) fn areas(&self) -> Vec<Area> {
        let mut out: Vec<Area> = Vec::new();
        for (at, _) in self.marks.iter().enumerate().filter(|(_, m)| **m != Mark::Unknown) {
            match out.last_mut() {
                Some(a) if at - a.end <= AREA_GAP => {
                    a.end = at + 1;
                    a.reached += 1;
                }
                _ => out.push(Area { start: at, end: at + 1, reached: 1 }),
            }
        }
        out.retain(|a| a.reached >= AREA_MIN);
        out
    }

    /// Takes what lies between reached code for functions if it reads as code and begins with a stack set-up, or, without
    /// `stack_only`, directly behind the end of other code. True if there was any.
    pub(crate) fn fill_gaps(&mut self, stack_only: bool) -> bool {
        let before = self.starts.len();
        let beyond = if stack_only { BEYOND } else { 0 };
        for area in self.areas() {
            let mut at = area.start.saturating_sub(beyond);
            while at < (area.end + beyond).min(self.program.len()) {
                if !self.is_free(at) {
                    at += 1;
                    continue;
                }
                let good = self.program.sets_up_stack(at)
                    || !stack_only && !self.program.is_padding(at) && self.is_behind_end(at);
                if good && self.program.reads_as_code(at) {
                    self.start(at, StartKind::Guess);
                    self.drain();
                } else if self.program.byte(at) == Some(0) {
                    at += 1; // zeros between functions, of any number
                } else {
                    at += self.program.insn(at).map_or(1, |(_, len)| len);
                }
            }
        }
        self.starts.len() > before
    }

    /// A jump past another function start leaves its function: it hands over to a function without a stack set-up.
    /// True if there was one that was not known.
    pub(crate) fn split_at_jumps(&mut self) -> bool {
        let owner = |at: usize| self.starts.range(..=at).next_back().map(|s| *s.0);
        let leaves = |c: &&Call| c.jump && !self.starts.contains_key(&c.to) && owner(c.from) != owner(c.to);
        let found: Vec<usize> = self.calls.iter().filter(leaves).map(|c| c.to).collect();
        let found: Vec<usize> = found.into_iter().filter(|to| self.is_behind_end(*to)).collect();
        for to in &found {
            self.starts.insert(*to, StartKind::Called);
        }
        !found.is_empty()
    }

    /// True if the instruction before `at`, padding aside, never passes control on. Instructions have different lengths,
    /// so the bytes are read forwards from the last instruction that was reached.
    pub(crate) fn is_behind_end(&self, at: usize) -> bool {
        let first = at.saturating_sub(LOOK_BACK);
        let Some(mut p) = (first..at).rev().find(|p| self.is_insn(*p)) else { return false };
        let mut ended = false;
        while p < at {
            let Some((insn, len)) = self.program.insn(p) else { return false };
            if !self.program.is_padding(p) {
                ended = matches!(flow(&insn), Flow::Jump(_) | Flow::JumpReg | Flow::Return);
            }
            p += len;
        }
        ended && p == at
    }

    /// From the first to the last place where code was found, and a little more.
    pub(crate) fn extent(&self) -> std::ops::Range<usize> {
        let areas = self.areas();
        areas.first().map_or(0, |a| a.start.saturating_sub(BEYOND))..areas.last().map_or(0, |a| a.end + BEYOND)
    }

    pub(crate) fn finish(mut self, texts: Vec<Text>, pointers: Vec<Pointer>, fit: Fit) -> Scan {
        let areas = self.areas();
        let places: Vec<(usize, StartKind)> = self.starts.iter().map(|(a, k)| (*a, *k)).collect();
        let mut starts = Vec::with_capacity(places.len());
        for (i, &(at, kind)) in places.iter().enumerate() {
            let next = places.get(i + 1).map_or(self.marks.len(), |p| p.0);
            let reached = self.marks.iter().take(next).skip(at).rposition(|m| *m != Mark::Unknown);
            let end = reached.map_or(at, |n| at + n + 1);
            starts.push(Start { at, end, kind, stack: self.program.sets_up_stack(at) });
        }
        self.refs.sort_unstable();
        self.refs.dedup();
        let calls = self.calls.into_iter().filter(|c| self.starts.contains_key(&c.to)).collect();
        let calls_closed = self.calls_closed.into_iter().collect();
        let calls_outside = self.calls_outside.len();
        Scan { areas, starts, calls, calls_outside, calls_closed, refs: self.refs, pointers, texts, fit }
    }
}
