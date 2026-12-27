//! Our frames under stock code we call: stock is followed over its direct calls and jumps, only to find the places where
//! it runs into patch code again. Stock frames are not counted. Calls through registers cannot be followed.

use crate::decl::extent;
use crate::input::Input;
use crate::step::{Code, decode_at, is_call, target};
use emu_aeon_decode::{BranchInsn, Insn};
use std::collections::{BTreeMap, BTreeSet};

/// Patch code inside one stock function.
#[derive(Debug, Default)]
pub(crate) struct Patched {
    /// The function's entry is hooked: its stock body runs only where our code jumps back into it.
    pub(crate) replaced: bool,
    /// Stack bytes our code needs here.
    pub(crate) frames: u32,
    /// What our code here runs in stock; the address of a replaced function stands for its stock body.
    pub(crate) runs: BTreeSet<u32>,
}

/// The patch code reached through stock.
#[derive(Debug, Default)]
pub(crate) struct Bound {
    /// Our frames on the deepest chain below a stock call.
    pub(crate) bytes: u32,
    /// The functions of that chain (one per step; a recursive group is named by one member).
    pub(crate) chain: Vec<u32>,
    pub(crate) functions: usize,
    pub(crate) indirect: usize,
    /// Patched functions that are reached again from what our code in them runs.
    pub(crate) reentered: Vec<u32>,
}

/// One node: what it runs, and whether it calls through a register.
#[derive(Debug, Default)]
struct Function {
    callees: BTreeSet<u32>,
    indirect: bool,
}

/// The direct calls and jumps out of the stock function at `entry`.
fn function(input: &Input, entry: u32) -> Function {
    let code = Code { base: input.base, bytes: &input.stock };
    let end = entry.saturating_add(extent(input, entry));
    let mut f = Function::default();
    let mut pc = entry;
    while pc < end {
        let Some((insn, n)) = decode_at(&code, pc) else { break };
        if let Some(to) = target(&insn)
            && (is_call(&insn) || !(entry..end).contains(&to))
        {
            f.callees.insert(to);
        }
        f.indirect |= matches!(insn, Insn::Branch(BranchInsn::JumpReg { link: true, .. }));
        pc += n as u32;
    }
    f
}

/// Tarjan's strongly connected components; each is weighted with the sum of our frames in its members.
struct Graph<'a> {
    functions: &'a BTreeMap<u32, Function>,
    patched: &'a BTreeMap<u32, Patched>,
    index: BTreeMap<u32, usize>,
    low: BTreeMap<u32, usize>,
    stack: Vec<u32>,
    /// Finished nodes: the chain from their component down.
    done: BTreeMap<u32, (u32, Vec<u32>)>,
}

impl Graph<'_> {
    fn callees(&self, at: u32) -> Vec<u32> {
        self.functions.get(&at).map(|f| f.callees.iter().copied().collect()).unwrap_or_default()
    }

    fn visit(&mut self, at: u32) {
        let n = self.index.len();
        self.index.insert(at, n);
        self.low.insert(at, n);
        self.stack.push(at);
        for next in self.callees(at) {
            if !self.index.contains_key(&next) {
                self.visit(next);
            }
            if !self.done.contains_key(&next) {
                let low = self.low.get(&next).copied().unwrap_or(n);
                self.low.entry(at).and_modify(|l| *l = (*l).min(low));
            }
        }
        if self.low.get(&at) == Some(&n) {
            self.close(at);
        }
    }

    fn close(&mut self, root: u32) {
        let from = self.stack.iter().rposition(|&a| a == root).unwrap_or(0);
        let group = self.stack.split_off(from);
        let mut own = 0u32;
        let mut below: (u32, Vec<u32>) = (0, Vec::new());
        for &member in &group {
            own = own.saturating_add(self.patched.get(&member).map_or(0, |p| p.frames));
            for next in self.callees(member) {
                if let Some(d) = self.done.get(&next).filter(|d| d.0 > below.0) {
                    below = d.clone();
                }
            }
        }
        let mut chain = vec![root];
        chain.extend(below.1);
        let total = own.saturating_add(below.0);
        for member in group {
            self.done.insert(member, (total, chain.clone()));
        }
    }
}

/// `runs` with the address of a replaced function turned into what its stock body calls.
fn expand(input: &Input, patched: &BTreeMap<u32, Patched>, runs: &BTreeSet<u32>) -> BTreeSet<u32> {
    let mut out = BTreeSet::new();
    for &at in runs {
        if patched.get(&at).is_some_and(|p| p.replaced) {
            out.extend(function(input, at).callees);
        } else {
            out.insert(at);
        }
    }
    out
}

fn reaches(functions: &BTreeMap<u32, Function>, from: &BTreeSet<u32>, goal: u32) -> bool {
    let mut seen = BTreeSet::new();
    let mut work: Vec<u32> = from.iter().copied().collect();
    while let Some(at) = work.pop() {
        if at == goal {
            return true;
        }
        if seen.insert(at) {
            work.extend(functions.get(&at).into_iter().flat_map(|f| f.callees.iter().copied()));
        }
    }
    false
}

/// Our frames below any of `runs`, and the patched functions that can be entered again that way.
pub(crate) fn bound(input: &Input, runs: &BTreeSet<u32>, patched: &BTreeMap<u32, Patched>) -> Bound {
    let calls = expand(input, patched, runs);
    let ours: BTreeMap<u32, BTreeSet<u32>> =
        patched.iter().map(|(&at, p)| (at, expand(input, patched, &p.runs))).collect();
    let mut functions = BTreeMap::new();
    let mut work: Vec<u32> = calls.iter().chain(ours.values().flatten()).copied().collect();
    while let Some(at) = work.pop() {
        if functions.contains_key(&at) {
            continue;
        }
        let mut f =
            if patched.get(&at).is_some_and(|p| p.replaced) { Function::default() } else { function(input, at) };
        f.callees.extend(ours.get(&at).into_iter().flatten());
        work.extend(f.callees.iter().copied());
        functions.insert(at, f);
    }
    let mut g = Graph {
        functions: &functions,
        patched,
        index: BTreeMap::new(),
        low: BTreeMap::new(),
        stack: Vec::new(),
        done: BTreeMap::new(),
    };
    for &call in &calls {
        if !g.index.contains_key(&call) {
            g.visit(call);
        }
    }
    let worst = calls.iter().filter_map(|c| g.done.get(c)).max_by_key(|d| d.0);
    Bound {
        bytes: worst.map_or(0, |d| d.0),
        chain: worst.map(|d| d.1.clone()).unwrap_or_default(),
        functions: functions.len(),
        indirect: functions.values().filter(|f| f.indirect).count(),
        reentered: ours.iter().filter(|(at, from)| reaches(&functions, from, **at)).map(|(&at, _)| at).collect(),
    }
}
