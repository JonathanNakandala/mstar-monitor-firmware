//! Rule `flash`: no patch may erase or program flash. Stock's copy routine `bdma_copy_by_type` does both for some type
//! numbers, without any address bound, so it may only be entered with a constant copy type. The addresses are in
//! `emulator-rs/crates/binlint/data/flash.json`, compiled in: neither a description nor a policy can lift them.

use crate::decl::Plan;
use crate::input::{Input, Target, field, number, numbers};
use crate::report::Report;
use crate::value::{State, Val};
use emu_aeon_decode::{Insn, MemInsn};
use serde_json::Value;

const DATA: &str = include_str!("../data/flash.json");
const RULE: &str = "flash";

struct Area {
    lo: u32,
    hi: u32,
    what: String,
    /// `(argument register, values)` with which the routine may be entered at `lo`; `None`: never.
    only: Option<(usize, Vec<u32>)>,
}

/// The parsed list.
pub(crate) struct Guard {
    routines: Vec<Area>,
    frozen: Vec<Area>,
    callers: Vec<Area>,
    registers: Vec<Area>,
    pointers: Vec<Area>,
}

fn areas(v: &Value, key: &str) -> Vec<Area> {
    let one = |e: &Value| {
        let lo = number(field(e, "addr"))?;
        let hi = lo.checked_add(number(field(e, "len"))?)?;
        let what = field(e, "what").as_str().unwrap_or("flash routine").to_owned();
        let reg = number(field(e, "reg")).map(|r| (r as usize, numbers(field(e, "allow"))));
        Some(Area { lo, hi, what, only: reg })
    };
    field(v, key).as_array().into_iter().flatten().filter_map(one).collect()
}

fn hit(list: &[Area], at: u32, len: u32) -> Option<&Area> {
    let end = at.saturating_add(len);
    list.iter().find(|a| at < a.hi && a.lo < end)
}

impl Guard {
    /// The compiled-in list. An unreadable or empty one makes the rule unchecked.
    pub(crate) fn new(report: &mut Report) -> Self {
        let v: Value = serde_json::from_str(DATA).unwrap_or_default();
        let mut routines = areas(&v, "forbidden");
        let forbidden = routines.len();
        routines.extend(areas(&v, "conditional"));
        let g = Self {
            routines,
            frozen: areas(&v, "frozen"),
            callers: areas(&v, "callers"),
            registers: areas(&v, "registers"),
            pointers: areas(&v, "pointers"),
        };
        if forbidden == 0 || g.routines.len() == forbidden || g.registers.is_empty() {
            report.unchecked(RULE, "the list of flash routines is unreadable".to_owned());
        }
        g
    }

    /// A transfer from `pc` to stock code at `to` with the registers `s`.
    pub(crate) fn enter(&self, pc: u32, to: u32, s: &State, report: &mut Report) {
        // A routine handed to other code as a value may be called there with any argument.
        for r in 3..9 {
            if let Val::Const(v) = s.get(r)
                && self.routines.iter().any(|a| a.lo == v)
            {
                report.fail(RULE, format!("{pc:#x}: passes the flash routine {v:#x} to stock code in r{r}"));
            }
        }
        let Some(a) = hit(&self.routines, to, 1) else { return };
        let Some((reg, allow)) = &a.only else {
            report.fail(RULE, format!("{pc:#x}: reaches {to:#x}, {}", a.what));
            return;
        };
        if to != a.lo {
            report.fail(RULE, format!("{pc:#x}: enters {to:#x}, inside {}", a.what));
            return;
        }
        match s.get(*reg) {
            Val::Const(v) if allow.contains(&v) => {}
            Val::Const(v) => report.fail(RULE, format!("{pc:#x}: r{reg} = {v} (allowed {allow:?}) for {}", a.what)),
            _ => {
                report.fail(RULE, format!("{pc:#x}: r{reg} is not a constant here (allowed {allow:?}) for {}", a.what));
            }
        }
    }

    /// A store of `len` bytes at `at`.
    pub(crate) fn store(&self, pc: u32, at: Val, len: u32, report: &mut Report) {
        let (Val::Const(a) | Val::Near(a)) = at else { return };
        let found = [&self.registers, &self.frozen, &self.routines].into_iter().find_map(|l| hit(l, a, len));
        if let Some(area) = found {
            report.fail(RULE, format!("{pc:#x}: writes {a:#x}, {}", area.what));
        }
    }

    /// Before `insn` runs: loads of the words that lead to the controller.
    pub(crate) fn load(&self, pc: u32, s: &State, insn: &Insn, report: &mut Report) {
        let Insn::Mem(MemInsn::Load { width, ra, off, .. }) = insn else { return };
        if let Val::Const(a) = s.get(ra.index()).add(*off)
            && let Some(area) = hit(&self.pointers, a, width.bytes() as u32)
        {
            report.fail(RULE, format!("{pc:#x}: reads {a:#x}, {}", area.what));
        }
    }

    /// What the walk cannot see: changed stock bytes, and routine addresses stored as data.
    pub(crate) fn image(&self, input: &Input, report: &mut Report) {
        let Target::Patched(new) = &input.target else { return };
        let span = |a: &Area| {
            let lo = a.lo.checked_sub(input.base)? as usize;
            let hi = a.hi.checked_sub(input.base)? as usize;
            Some((input.stock.get(lo..hi)?, new.get(lo..hi)?))
        };
        for a in self.routines.iter().chain(&self.frozen) {
            if span(a).is_some_and(|(old, now)| old != now) {
                report.fail(RULE, format!("changes bytes of {:#x}, {}", a.lo, a.what));
            }
        }
        for a in &self.callers {
            if span(a).is_some_and(|(old, now)| old != now) {
                let why = format!("changes {:#x} ({}), where stock chooses a copy type: not followed", a.lo, a.what);
                report.unchecked(RULE, why);
            }
        }
        let changed = |i: usize| input.stock.get(i) != new.get(i);
        for (i, w) in new.windows(4).enumerate() {
            let value = <[u8; 4]>::try_from(w).map_or(0, u32::from_le_bytes);
            if (i..i + 4).any(changed) && self.routines.iter().any(|a| a.lo == value) {
                let at = input.base.wrapping_add(i as u32);
                report.fail(RULE, format!("{at:#x}: stores the address of the flash routine {value:#x} as data"));
            }
        }
    }

    /// With `lint.indirect`, a call nobody can follow leaves the rule open. (`lint.body_call` is the one call that
    /// does not: `bodycall.rs`.)
    pub(crate) fn unknown_call(plan: &Plan, pc: u32, report: &mut Report) {
        if plan.indirect {
            report.unchecked(RULE, format!("{pc:#x}: indirect call, it could reach a flash routine"));
        }
    }
}
