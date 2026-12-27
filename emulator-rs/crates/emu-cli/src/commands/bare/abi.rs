//! The ABI conformance monitor of `emu bare --abi-check`. The rules and how a call and a return are recognised are
//! in `docs/abi_check.md`; the JSON is in `abi_json.rs`.

// Register numbers are below 32 by construction (the decoder yields `Reg`, the vector parser checks r1..r31).
#![allow(clippy::indexing_slicing)]

use emu_aeon_decode::{BranchInsn, Insn, reg_use};
use emu_aeon_exec::Cpu;
use std::collections::{BTreeMap, BTreeSet};

/// Violations kept per kind (the counts go on).
pub const KEEP_PER_KIND: usize = 100;
/// Call records kept (the counts go on).
pub const KEEP_CALLS: usize = 10_000;

/// Where and when something was seen. `icount` is the 1-based number of the instruction in this run.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct At {
    /// Address of the instruction.
    pub pc: u32,
    /// Its number in the run.
    pub icount: u64,
}

/// One violation.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Violation {
    /// `callee-saved-not-restored`, `r9-not-restored`, `sp-not-restored`, `sp-misaligned`, `r0-nonzero`, `r2-read-before-write`.
    pub kind: &'static str,
    /// The instruction.
    pub at: At,
    /// Index of the call (0 based) the instruction ran in.
    pub call: usize,
    /// The register concerned (0 when none).
    pub reg: u8,
    /// Value expected at a return (0 when not a restore check).
    pub expected: u32,
    /// Value seen (the register's value; for a read of r2 the value read).
    pub got: u32,
}

/// What one call of the checked function did with its arguments.
#[derive(Debug, Default)]
pub struct CallRecord {
    /// Entry address, entry instruction number, r1 and r9 at entry.
    pub entry: Option<At>,
    /// r1 at entry.
    pub sp: u32,
    /// r9 at entry (the return address).
    pub ret: u32,
    /// Nesting depth, 0 for an outermost call.
    pub depth: usize,
    /// Instruction number of the return, if it returned.
    pub returned: Option<u64>,
    /// Registers read before written: register to the first such read.
    pub regs_read: BTreeMap<u8, At>,
    /// Stack words (from the entry sp) read before written: word index to (bytes, address, first read).
    pub stack_read: BTreeMap<u32, (u32, u32, At)>,
}

struct Frame {
    index: usize,
    entry: [u32; 32],
    defined: u32,
    paused_until: Option<u32>,
    r2_reported: bool,
    stack_written: BTreeSet<u32>,
}

/// The monitor: feed it every instruction with [`Monitor::before`] and [`Monitor::after`].
pub struct Monitor {
    func: u32,
    stack_words: u32,
    frames: Vec<Frame>,
    steps: u64,
    /// Every call, in order (up to [`KEEP_CALLS`]).
    pub calls: Vec<CallRecord>,
    /// Calls seen (also past the cap).
    pub call_count: usize,
    /// Returns seen.
    pub return_count: usize,
    /// The violations kept.
    pub violations: Vec<Violation>,
    /// Violations seen per kind.
    pub counts: BTreeMap<&'static str, usize>,
    misaligned_at: Option<u32>,
    r0_bad: bool,
}

/// r3..r8 and r23..r31: what a callee may overwrite (and what holds arguments at entry).
const fn caller_saved(r: u8) -> bool {
    matches!(r, 3..=8 | 23..=31)
}

impl Monitor {
    /// A monitor of the function at `func`; `stack_words` is how many words from the entry sp count as stack arguments.
    #[must_use]
    pub fn new(func: u32, stack_words: u32) -> Self {
        Self {
            func,
            stack_words,
            frames: Vec::new(),
            steps: 0,
            calls: Vec::new(),
            call_count: 0,
            return_count: 0,
            violations: Vec::new(),
            counts: BTreeMap::new(),
            misaligned_at: None,
            r0_bad: false,
        }
    }

    /// Called when the run starts: if it starts at the function, that is the first call.
    pub fn start(&mut self, cpu: &Cpu) {
        if cpu.pc == self.func {
            self.push_call(cpu);
        }
    }

    /// Calls still open.
    #[must_use]
    pub fn open_frames(&self) -> usize {
        self.frames.len()
    }

    /// Violations seen, all kinds.
    #[must_use]
    pub fn violation_total(&self) -> usize {
        self.counts.values().sum()
    }

    fn note(&mut self, v: Violation) {
        let n = self.counts.entry(v.kind).or_insert(0);
        *n += 1;
        if *n <= KEEP_PER_KIND {
            self.violations.push(v);
        }
    }

    fn push_call(&mut self, cpu: &Cpu) {
        let index = self.call_count;
        self.call_count += 1;
        let rec = CallRecord {
            entry: Some(At { pc: cpu.pc, icount: self.steps }),
            sp: cpu.r[1],
            ret: cpu.r[9],
            depth: self.frames.len(),
            ..CallRecord::default()
        };
        if self.calls.len() < KEEP_CALLS {
            self.calls.push(rec);
        }
        self.frames.push(Frame {
            index,
            entry: cpu.r,
            defined: 0,
            paused_until: None,
            r2_reported: false,
            stack_written: BTreeSet::new(),
        });
    }

    fn record(&mut self, index: usize) -> Option<&mut CallRecord> {
        self.calls.get_mut(index)
    }

    /// Before the instruction at `cpu.pc` executes: register reads before writes, argument words read.
    pub fn before(&mut self, insn: &Insn, cpu: &Cpu) {
        let at = At { pc: cpu.pc, icount: self.steps + 1 };
        let Some(f) = self.frames.last_mut().filter(|f| f.paused_until.is_none()) else { return };
        let (index, entry_sp) = (f.index, f.entry[1]);
        let u = reg_use(insn);
        let (mut found, mut regs) = (Vec::new(), Vec::new());
        for &r in &u.reads {
            if f.defined >> r & 1 == 1 || !(r == 2 || caller_saved(r)) {
                continue;
            }
            if r == 2 {
                if !f.r2_reported {
                    f.r2_reported = true;
                    found.push(Violation {
                        kind: "r2-read-before-write",
                        at,
                        call: index,
                        reg: 2,
                        expected: 0,
                        got: cpu.r[2],
                    });
                }
            } else {
                regs.push(r);
            }
        }
        let mut stack = Vec::new();
        if let Some(m) = u.mem {
            let addr = cpu.r[usize::from(m.base)].wrapping_add(m.off.cast_unsigned());
            let (lo, hi) = (entry_sp, entry_sp.wrapping_add(4 * self.stack_words));
            if addr >= lo && addr < hi && addr.checked_add(m.len).is_some() {
                for w in (addr - lo) / 4..=(addr - lo + m.len.max(1) - 1) / 4 {
                    if m.write {
                        f.stack_written.insert(w);
                    } else if !f.stack_written.contains(&w) {
                        stack.push((w, m.len, addr));
                    }
                }
            }
        }
        for &w in &u.writes {
            f.defined |= 1 << w;
        }
        for v in found {
            self.note(v);
        }
        for r in regs {
            if let Some(c) = self.record(index) {
                c.regs_read.entry(r).or_insert(at);
            }
        }
        for (w, len, addr) in stack {
            if let Some(r) = self.record(index) {
                r.stack_read.entry(w).or_insert((len, addr, at));
            }
        }
    }

    /// After the instruction `insn` that was at `pc` executed: calls, returns, r0, sp.
    pub fn after(&mut self, pc: u32, insn: &Insn, cpu: &Cpu) {
        self.steps += 1;
        let at = At { pc, icount: self.steps };
        let link =
            matches!(insn, Insn::Branch(BranchInsn::Jump { link: true, .. } | BranchInsn::JumpReg { link: true, .. }));
        let is_branch = matches!(insn, Insn::Branch(_));
        if let Some(f) = self.frames.last_mut().filter(|f| f.paused_until.is_none()) {
            if link {
                f.paused_until = Some(cpu.r[9]);
            } else if is_branch && cpu.pc == f.entry[9] {
                self.leave(at, cpu);
            }
        }
        if link && cpu.pc == self.func {
            self.push_call(cpu);
        }
        if let Some(f) = self.frames.last_mut().filter(|f| f.paused_until == Some(cpu.pc)) {
            f.paused_until = None;
            for r in (3..=8).chain(23..=31) {
                f.defined |= 1 << r;
            }
            f.defined &= !(1 << 2);
            f.r2_reported = false;
        }
        self.live_checks(at, cpu);
    }

    fn live_checks(&mut self, at: At, cpu: &Cpu) {
        let Some(f) = self.frames.last().filter(|f| f.paused_until.is_none()) else { return };
        let call = f.index;
        if cpu.r[0] == 0 {
            self.r0_bad = false;
        } else if !self.r0_bad {
            self.r0_bad = true;
            self.note(Violation { kind: "r0-nonzero", at, call, reg: 0, expected: 0, got: cpu.r[0] });
        }
        if cpu.r[1] & 3 != 0 {
            if self.misaligned_at != Some(cpu.r[1]) {
                self.misaligned_at = Some(cpu.r[1]);
                self.note(Violation { kind: "sp-misaligned", at, call, reg: 1, expected: 0, got: cpu.r[1] });
            }
        } else {
            self.misaligned_at = None;
        }
    }

    fn leave(&mut self, at: At, cpu: &Cpu) {
        let Some(f) = self.frames.pop() else { return };
        self.return_count += 1;
        let call = f.index;
        if let Some(r) = self.record(call) {
            r.returned = Some(at.icount);
        }
        for r in 10..=22u8 {
            if cpu.r[usize::from(r)] != f.entry[usize::from(r)] {
                let (expected, got) = (f.entry[usize::from(r)], cpu.r[usize::from(r)]);
                self.note(Violation { kind: "callee-saved-not-restored", at, call, reg: r, expected, got });
            }
        }
        for (kind, r) in [("r9-not-restored", 9usize), ("sp-not-restored", 1)] {
            if cpu.r[r] != f.entry[r] {
                let (expected, got) = (f.entry[r], cpu.r[r]);
                self.note(Violation { kind, at, call, reg: r as u8, expected, got });
            }
        }
    }
}
