//! Control-flow statistics gathered while the discovery run single-steps: calls (who, from where, how often, with what
//! first argument), back edges (loops) and the register accesses of each call. `hooks` reads them.

use crate::hooks::Candidate;
use emu_aeon_decode::{BranchInsn, Insn};
use std::collections::{BTreeMap, HashMap};

/// Most register accesses kept per call (run-length compressed).
const ACC_CAP: usize = 64;
/// Most completed calls whose access sequence is kept per callee.
const SEQ_CAP: usize = 4;
/// Deepest shadow stack.
const STACK_CAP: usize = 256;

/// Statistics of one called address.
#[derive(Clone, Debug, Default)]
pub struct CallStat {
    /// Calls.
    pub count: u64,
    /// Calls that came back to the caller.
    pub returned: u64,
    /// Call sites and how often each called.
    pub sites: BTreeMap<u32, u64>,
    /// Values of r3 at entry, with counts (at most 8 different).
    pub r3: BTreeMap<u32, u64>,
    /// Register accesses `(address, is_write)` of the first completed calls, consecutive repeats merged.
    pub seqs: Vec<Vec<(u32, bool)>>,
}

/// One executed back edge.
#[derive(Clone, Copy, Debug, Default)]
pub struct Edge {
    /// Times taken.
    pub count: u64,
    /// Instruction count of the last time.
    pub last: u64,
    /// Instruction count of the first time.
    pub first: u64,
}

struct Frame {
    callee: u32,
    ret: u32,
    acc: Vec<(u32, bool)>,
}

/// The statistics of a run.
#[derive(Default)]
pub struct Flow {
    /// Per called address.
    pub calls: HashMap<u32, CallStat>,
    /// Per `(branch pc, target)` with the target at or before the branch.
    pub edges: BTreeMap<(u32, u32), Edge>,
    /// Instructions seen.
    pub insns: u64,
    /// The last main-loop candidates a checkpoint found, with the instruction count it found them at (D3: the pass loop
    /// may be gone by the end of a long run).
    pub best_main: Option<(u64, Vec<Candidate>)>,
    /// Instructions seen when the main program was entered (`None`: it was not).
    pub main_from: Option<u64>,
    stack: Vec<Frame>,
}

impl Flow {
    /// One register access by the instruction being stepped.
    pub fn access(&mut self, address: u32, write: bool) {
        if let Some(f) = self.stack.last_mut() {
            if f.acc.last() != Some(&(address, write)) && f.acc.len() < ACC_CAP {
                f.acc.push((address, write));
            }
        }
    }

    /// One executed instruction at `pc` (length `len`), after which the pc is `next`; `r3` is the register after it.
    pub fn insn(&mut self, pc: u32, insn: &Insn, len: usize, next: u32, r3: u32) {
        self.insns += 1;
        let Insn::Branch(b) = insn else { return };
        let fall = pc.wrapping_add(len as u32);
        match b {
            BranchInsn::Jump { link: true, .. } | BranchInsn::JumpReg { link: true, .. } => {
                let s = self.calls.entry(next).or_default();
                s.count += 1;
                if s.sites.len() < 8 || s.sites.contains_key(&pc) {
                    *s.sites.entry(pc).or_insert(0) += 1;
                }
                if s.r3.len() < 8 || s.r3.contains_key(&r3) {
                    *s.r3.entry(r3).or_insert(0) += 1;
                }
                if self.stack.len() >= STACK_CAP {
                    self.stack.remove(0);
                }
                self.stack.push(Frame { callee: next, ret: fall, acc: Vec::new() });
            }
            BranchInsn::JumpReg { link: false, .. } => {
                if let Some(depth) = self.stack.iter().rposition(|f| f.ret == next) {
                    while self.stack.len() > depth {
                        let Some(f) = self.stack.pop() else { break };
                        let s = self.calls.entry(f.callee).or_default();
                        s.returned += 1;
                        if s.seqs.len() < SEQ_CAP {
                            s.seqs.push(f.acc.clone());
                        }
                        // The caller's sequence includes what its callee did.
                        for (a, w) in f.acc {
                            self.access(a, w);
                        }
                    }
                }
            }
            _ if next <= pc && next != fall => {
                let e = self.edges.entry((pc, next)).or_default();
                if e.count == 0 {
                    e.first = self.insns;
                }
                e.count += 1;
                e.last = self.insns;
            }
            _ => {}
        }
    }

    /// Evaluates the main-loop candidates now and keeps them if there are any (called every few million instructions).
    pub fn checkpoint(&mut self) {
        let found = crate::hooks::main_loop(self);
        if !found.is_empty() {
            self.best_main = Some((self.insns, found));
        }
    }

    /// The address the innermost call on the shadow stack returns to.
    #[must_use]
    pub fn caller_ret(&self) -> Option<u32> {
        self.stack.last().map(|f| f.ret)
    }

    /// The callees still on the shadow stack (never returned), outermost first.
    #[must_use]
    pub fn open_frames(&self) -> Vec<u32> {
        self.stack.iter().map(|f| f.callee).collect()
    }
}
