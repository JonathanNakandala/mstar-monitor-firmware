//! Scope (which instructions run in or on behalf of a range), coverage, branch outcomes and calls.

use super::TrustConfig;
use super::access::Accesses;
use crate::board::Board;
use emu_aeon_decode::{BranchInsn, Insn};
use emu_bus::RegisterFile;
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

/// The most nested calls followed.
const MAX_FRAMES: usize = 4096;
/// The link register.
const LINK: usize = 9;

#[derive(Clone, Copy, Default)]
struct Frame {
    /// Where the call returns.
    ret: u32,
    /// Called from an in-scope instruction.
    inherited: bool,
    /// An unconditional jump left a range in this activation.
    tail: bool,
}

#[derive(Clone, Copy)]
struct Branch {
    pc: u32,
    target: u32,
    fall: u32,
}

#[derive(Default)]
struct Flow {
    root: Frame,
    frames: Vec<Frame>,
    pending: Option<Branch>,
}

pub(crate) struct Recorder {
    pub(super) ranges: Vec<(u32, u32)>,
    /// Executions per in-range pc.
    pub(super) counts: BTreeMap<u32, u64>,
    /// `(taken, not taken)` per conditional branch pc in range.
    pub(super) branches: BTreeMap<u32, (u64, u64)>,
    /// Call and jump targets from in-scope instructions: `(count, from a range itself)`.
    pub(super) calls: BTreeMap<u32, (u64, bool)>,
    pub(super) scope_insns: u64,
    pub(super) entries: u64,
    pub(super) truncated: bool,
    pub(crate) access: Accesses,
    flow: Flow,
    interrupted: Vec<(Flow, [Option<u32>; 32])>,
}

impl Recorder {
    pub(super) fn new(config: TrustConfig, regs: Rc<RefCell<RegisterFile>>, board: &Board) -> Self {
        Self {
            ranges: config.ranges,
            counts: BTreeMap::new(),
            branches: BTreeMap::new(),
            calls: BTreeMap::new(),
            scope_insns: 0,
            entries: 0,
            truncated: false,
            access: Accesses::new(regs, board),
            flow: Flow::default(),
            interrupted: Vec::new(),
        }
    }

    pub(super) fn inside(&self, pc: u32) -> bool {
        self.ranges.iter().any(|(lo, hi)| (*lo..*hi).contains(&pc))
    }

    /// The nested tick delivery starts or ends.
    pub(crate) fn tick(&mut self, on: bool) {
        self.access.drop_pending();
        if on {
            let outer = std::mem::take(&mut self.flow);
            self.interrupted.push((outer, self.access.marks));
            self.access.marks = [None; 32];
        } else if let Some((flow, marks)) = self.interrupted.pop() {
            self.flow = flow;
            self.access.marks = marks;
        }
    }

    /// A snapshot was put back: the calls in flight and the marks are gone, the counts stay.
    pub(crate) fn restored(&mut self) {
        self.flow = Flow::default();
        self.interrupted.clear();
        self.access.forget();
    }

    fn frame(&mut self) -> &mut Frame {
        self.flow.frames.last_mut().unwrap_or(&mut self.flow.root)
    }

    /// One completed instruction with the registers it left.
    pub(crate) fn insn(&mut self, insn: &Insn, pc: u32, r: &[u32; 32]) {
        self.resolve_branch(pc);
        if let Some(at) = self.flow.frames.iter().rposition(|f| f.ret == pc) {
            self.flow.frames.truncate(at);
        }
        if self.ranges.iter().any(|(_, hi)| *hi == pc) {
            self.frame().tail = false;
        }
        let inside = self.inside(pc);
        let frame = *self.frame();
        let scope = inside || frame.inherited || frame.tail;
        if inside {
            *self.counts.entry(pc).or_default() += 1;
            self.entries += u64::from(self.ranges.iter().any(|(lo, _)| *lo == pc));
        }
        self.scope_insns += u64::from(scope);
        self.access.insn(insn, pc, scope, inside);
        if let Insn::Branch(b) = insn {
            let fall = pc.wrapping_add(insn.len() as u32);
            self.control(b, (pc, fall), r, scope, inside);
        }
    }

    fn resolve_branch(&mut self, pc: u32) {
        let Some(b) = self.flow.pending else { return };
        let (taken, fell) = (pc == b.target, pc == b.fall);
        if taken || fell {
            let e = self.branches.entry(b.pc).or_default();
            if taken {
                e.0 += 1;
            } else {
                e.1 += 1;
            }
            self.flow.pending = None;
        }
    }

    fn control(&mut self, b: &BranchInsn, (pc, fall): (u32, u32), r: &[u32; 32], scope: bool, inside: bool) {
        let (target, link, ret) = match b {
            BranchInsn::Jump { link, target, .. } => (*target, *link, false),
            BranchInsn::JumpReg { link, ra, .. } => {
                let target = r.get(ra.index()).copied().unwrap_or(0);
                (target, *link, !*link && ra.index() == LINK)
            }
            BranchInsn::Flag { target, .. } | BranchInsn::CondRr { target, .. } | BranchInsn::CondRi { target, .. } => {
                if inside {
                    self.branches.entry(pc).or_default();
                    self.flow.pending = Some(Branch { pc, target: *target, fall });
                }
                return;
            }
        };
        if ret {
            return;
        }
        let leaves = inside && !self.inside(target);
        if scope && (link || leaves) {
            let e = self.calls.entry(target).or_default();
            e.0 += 1;
            e.1 |= inside;
        }
        if link {
            if self.flow.frames.len() < MAX_FRAMES {
                self.flow.frames.push(Frame { ret: fall, inherited: scope, tail: false });
            } else {
                self.truncated = true;
            }
        } else if leaves {
            self.frame().tail = true;
        }
    }
}
