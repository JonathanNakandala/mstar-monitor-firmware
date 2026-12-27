//! Symbolic path walk of one event handler: follows the control flow from the handler entry, forks at every
//! conditional branch, and ends each path at the store to the UI state byte (target constant or symbolic), at the jump back
//! to the dispatcher loop head, or at a return. Register values are constants or labelled loads (the state byte, the focus
//! byte, a byte of the settings struct, a call result). Static; a guard the walk cannot name is kept as an opaque label.

#![allow(clippy::many_single_char_names)]

use super::flat_ops::{Bin, Op, Program, Rel, Rhs, Test};
pub use super::flat_types::{Cfg, Effect, Guard, Label, Path, Target, Val};
use super::flat_types::{contradicts, fold, load_abs, opaque, rom_load, val_of};
use std::collections::BTreeSet;

/// The walk's limits.
const MAX_PATHS: usize = 400;
const MAX_STEPS: usize = 500;
const TAIL_STEPS: usize = 300;

#[derive(Clone)]
struct St {
    pc: u32,
    regs: Vec<Val>,
    flag: Option<Test>,
    guards: Vec<Guard>,
    seen: BTreeSet<u32>,
    goto: Option<(Target, Option<Target>, u32)>,
    via: Option<u32>,
    steps: usize,
}

impl St {
    fn reg(&self, r: u8) -> Val {
        if r == 0 { Val::Const(0) } else { self.regs.get(usize::from(r)).cloned().unwrap_or(Val::Unk) }
    }
    fn set(&mut self, r: u8, v: Val) {
        if let Some(s) = self.regs.get_mut(usize::from(r)) {
            *s = v;
        }
    }
    fn rhs(&self, r: Rhs) -> Val {
        match r {
            Rhs::Imm(i) => Val::Const(i),
            Rhs::Reg(r) => self.reg(r),
        }
    }
    fn decide(&self, t: Test, at: u32) -> Result<bool, Guard> {
        let (l, r) = (self.reg(t.ra), self.rhs(t.rhs));
        let guard = |label, add, val| Guard { label, add, rel: t.rel, val, holds: true };
        match (l, r) {
            (Val::Const(a), Val::Const(b)) => Ok(match t.rel {
                Rel::Eq => a == b,
                Rel::Ne => a != b,
                Rel::Gtu => (a as u64) > (b as u64),
                Rel::Leu => (a as u64) <= (b as u64),
            }),
            (Val::Sym(l, a), Val::Const(b)) => Err(guard(l, a, b)),
            (_, Val::Const(b)) | (Val::Const(b), _) => Err(guard(Label::Opaque(at), 0, b)),
            _ => Err(guard(Label::Opaque(at), 0, 0)),
        }
    }
}

fn done(s: &St) -> Effect {
    s.goto.clone().map_or_else(
        || s.via.map_or(Effect::NoChange, Effect::Via),
        |(state, focus, site)| Effect::Goto { state, focus, site },
    )
}

fn store(c: &Cfg<'_>, s: &mut St, rv: u8, addr: u32) {
    let t = match s.reg(rv) {
        Val::Const(v) => Target::Const((v & 0xff) as u8),
        Val::Sym(l, 0) => Target::Sym(l),
        _ => Target::Sym(Label::Opaque(s.pc)),
    };
    if addr == c.state {
        s.goto = Some((t, None, s.pc));
        s.steps = MAX_STEPS - TAIL_STEPS;
    } else if addr == c.focus
        && let Some(g) = s.goto.as_mut()
    {
        g.1 = Some(t);
    }
}

/// Executes the op at `s.pc` when it is not a forking branch. `Some(effect)` ends the path.
#[allow(clippy::too_many_lines)]
fn step(p: &Program, c: &Cfg<'_>, s: &mut St) -> Option<Effect> {
    let Some((op, len)) = p.at(s.pc) else { return Some(Effect::Cut) };
    let next = s.pc + u32::from(len);
    s.seen.insert(s.pc);
    match op {
        Op::Set(d, v) => s.set(d, Val::Const(v)),
        Op::Add(d, a, v) => {
            let n = val_of(&s.reg(a), v);
            s.set(d, n);
        }
        Op::Clobber(d) => s.set(d, opaque(s.pc)),
        Op::Bin(k, d, a, rhs) => {
            let v = match (s.reg(a), s.rhs(rhs), k) {
                (Val::Const(x), Val::Const(y), _) => Val::Const(fold(k, x, y)),
                (Val::Sym(l, n), Val::Const(y), Bin::Add) | (Val::Const(y), Val::Sym(l, n), Bin::Add) => {
                    Val::Sym(l, n + y)
                }
                _ => opaque(s.pc),
            };
            s.set(d, v);
        }
        Op::And(d, a, m) => {
            let v = match s.reg(a) {
                Val::Sym(l, 0) => Val::Sym(Label::And(Box::new(l), m), 0),
                Val::Const(c) => Val::Const(c & m),
                _ => opaque(s.pc),
            };
            s.set(d, v);
        }
        Op::Load { rd, off, ra, width } => {
            let v = match s.reg(ra) {
                Val::Const(b) => {
                    let addr = u32::try_from(b + off).unwrap_or(0);
                    rom_load(c, addr, width).unwrap_or_else(|| load_abs(c, addr, width))
                }
                Val::Sym(Label::Ptr(ptr), 0) if width < 4 => Val::Sym(Label::Field { ptr, off }, 0),
                _ if off == 6 || off == 4 => Val::Sym(Label::Row(off), 0),
                _ => Val::Unk,
            };
            s.set(rd, v);
        }
        Op::Store { rv, off, ra } => {
            if let Val::Const(b) = s.reg(ra) {
                store(c, s, rv, u32::try_from(b + off).unwrap_or(0));
            }
        }
        Op::Cmp(t) => s.flag = Some(t),
        Op::Branch { test, negate, target } => {
            // reached only when decided by constants, or in the tail after the state store (fall through)
            let taken = test.or(s.flag).and_then(|t| s.decide(t, s.pc).ok()).is_some_and(|v| v != negate);
            s.pc = if taken { target } else { next };
            return None;
        }
        Op::Jump(t) => {
            if t == c.head || s.seen.contains(&t) {
                return Some(done(s));
            }
            s.pc = t;
            return None;
        }
        Op::Call(t) => {
            if let Some(t) = t.filter(|t| c.writers.binary_search(t).is_ok()) {
                s.via.get_or_insert(t);
            }
            s.set(3, Val::Sym(Label::Ret(s.pc), 0));
            (4..=8).for_each(|r| s.set(r, Val::Unk));
        }
        Op::Return => return Some(done(s)),
        Op::Indirect => return Some(if s.goto.is_some() { done(s) } else { Effect::Cut }),
        Op::Nop => {}
    }
    s.pc = next;
    None
}

/// All paths of the handler starting at `entry` with the registers `regs` (index = register number).
#[must_use]
pub fn explore(p: &Program, c: &Cfg<'_>, entry: u32, regs: &[Val]) -> Vec<Path> {
    let mut out: Vec<Path> = Vec::new();
    let first = St {
        pc: entry,
        regs: regs.to_vec(),
        flag: None,
        guards: Vec::new(),
        seen: BTreeSet::new(),
        goto: None,
        via: None,
        steps: 0,
    };
    let mut work = vec![first];
    let mut memo: BTreeSet<String> = BTreeSet::new();
    while let Some(mut s) = work.pop() {
        // paths that meet in the same machine state and differ only in unnamed guards are merged (outcomes stay complete;
        // the guards kept are one sufficient set)
        let named: Vec<&Guard> = s.guards.iter().filter(|g| !matches!(g.label, Label::Opaque(_))).collect();
        if !memo.insert(format!("{:x}{:?}{:?}{:?}{named:?}", s.pc, s.regs, s.flag, s.goto)) {
            continue;
        }
        while out.len() < MAX_PATHS {
            s.steps += 1;
            if s.steps > MAX_STEPS {
                out.push(Path {
                    guards: s.guards.clone(),
                    effect: if s.goto.is_some() { done(&s) } else { Effect::Cut },
                });
                break;
            }
            if let Some((Op::Branch { test, negate, target }, len)) = p.at(s.pc)
                && s.goto.is_none()
                && let Some(Err(g)) = test.or(s.flag).map(|t| s.decide(t, s.pc))
            {
                let at = s.pc;
                s.seen.insert(at);
                for (to, holds) in [(target, !negate), (at + u32::from(len), negate)] {
                    let gd = Guard { holds, ..g.clone() };
                    if !contradicts(&s.guards, &gd) {
                        let mut w = s.clone();
                        w.pc = to;
                        w.guards.push(gd);
                        work.push(w);
                    }
                }
                break;
            }
            if let Some(e) = step(p, c, &mut s) {
                out.push(Path { guards: s.guards.clone(), effect: e });
                break;
            }
        }
    }
    out
}

/// Registers after running the straight line `from..to` (branches and jumps ignored, calls clobber r3..r8), and the address
/// of the first load of the state byte in it (the dispatcher loop head).
#[must_use]
pub fn linear_regs(p: &Program, c: &Cfg<'_>, from: u32, to: u32) -> (Vec<Val>, Option<u32>) {
    let mut regs = vec![Val::Unk; 32];
    if let Some(r) = regs.get_mut(3) {
        *r = Val::Sym(Label::Event, 0);
    }
    let mut s =
        St { pc: from, regs, flag: None, guards: Vec::new(), seen: BTreeSet::new(), goto: None, via: None, steps: 0 };
    let mut head = None;
    for (pc, op, len) in p.range(from, to) {
        s.pc = *pc;
        match op {
            Op::Branch { .. } | Op::Jump(_) | Op::Return | Op::Indirect => continue,
            Op::Load { ra, off, .. } => {
                if let Val::Const(b) = s.reg(*ra)
                    && u32::try_from(b + off).ok() == Some(c.state)
                {
                    head.get_or_insert(*pc);
                }
            }
            _ => {}
        }
        let _ = len;
        let _ = step(p, c, &mut s);
    }
    (s.regs, head)
}
