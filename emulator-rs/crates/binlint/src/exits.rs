//! Calls and exits: where control may go from our code, and what must hold when it does.

use crate::decl::Kind;
use crate::flow;
use crate::value::{State, Val};
use crate::walk::{CONTEXTS, Summary, Unit, Walker};
use std::collections::BTreeSet;

impl Walker<'_> {
    fn entry(&self, to: u32) -> bool {
        self.input.functions.contains_key(&to) || self.plan.entries.contains(&to)
    }

    pub(crate) fn runs_stock(&mut self, at: u32) {
        if let Some(top) = self.runs.last_mut() {
            top.insert(at);
        }
    }

    /// Stack needed by a call to `to`; also checks the call itself.
    pub(crate) fn call(&mut self, pc: u32, to: u32, s: &State) -> Summary {
        let hooked_at = self.plan.redirect(to).map(|_| to);
        let to = self.plan.redirect(to).unwrap_or(to);
        if let Some(at) = hooked_at {
            self.stock_calls.insert(at);
        }
        if !(self.ours(to) || self.hooked(to)) {
            self.guard.enter(pc, to, s, &mut self.report);
            if self.entry(to) {
                self.stock_calls.insert(to);
                self.runs_stock(to);
                self.library(pc, to, s);
            } else {
                self.report
                    .fail("branches", format!("{pc:#x}: call to {to:#x}, not the module's code and not a stock entry"));
            }
            return Summary::default();
        }
        // A function already being followed is recursion, unless it was last entered before a declared re-entry of a
        // hook: that second level is followed once, so its frames count twice.
        let since = self.active.get(self.second.unwrap_or(0)..).unwrap_or_default().contains(&to);
        let mut opened = false;
        if since || (self.second.is_none() && self.active.contains(&to)) {
            if !std::iter::once(to).chain(hooked_at).any(|a| self.plan.reentry.contains(&a)) {
                self.report
                    .fail("stack", format!("{pc:#x}: recursion through {to:#x} (declare `lint.reentry` if bounded)"));
                return Summary::default();
            }
            if self.second.is_some() {
                return Summary::default();
            }
            self.second = Some(self.active.len());
            opened = true;
        }
        // A call of a hooked function: listed with the stock calls for the `drive` rule.
        if self.hooked(to) {
            self.stock_calls.insert(to);
        }
        let mut args = [3usize, 4, 5, 6, 7, 8].map(|r| match s.get(r) {
            v @ (Val::Const(_) | Val::Near(_)) => v,
            _ => Val::Unknown,
        });
        let seen = self.contexts.entry(to).or_default();
        *seen += 1;
        if *seen > CONTEXTS {
            args = [Val::Unknown; 6];
        }
        let summary = self.unit(to, Unit::Function, args);
        if opened {
            self.second = None;
        }
        for &at in &summary.runs {
            self.runs_stock(at);
        }
        summary
    }

    /// `memcpy` and `memset` write where their first argument points.
    fn library(&mut self, pc: u32, to: u32, s: &State) {
        if ["memcpy", "memset", "memmove"].iter().any(|n| self.input.names.get(*n) == Some(&to)) {
            let len = match s.get(5) {
                Val::Const(n) => n.max(1),
                _ => 1,
            };
            let st = crate::step::Store { at: s.get(3), len };
            self.guard.store(pc, st.at, st.len, &mut self.report);
            flow::store(self.plan, pc, i32::MIN, st, &|_, _| false, &mut self.report);
        }
    }

    /// The state of a unit must be the one it entered with where it returns (or leaves a site).
    pub(crate) fn restored(&mut self, pc: u32, s: &State, unit: Unit) {
        if s.get(1) != Val::Sp(0) {
            self.report.fail("abi", format!("{pc:#x}: leaves with the stack pointer moved ({:?})", s.get(1)));
        }
        // A module may use a private convention between its own functions: there, only what reaches the entry counts.
        let inner = self.plan.module.is_some() && self.active.len() > 1;
        let may = match unit {
            Unit::Site(i) => self.plan.ranges.get(i).map(|r| r.may_write.clone()).unwrap_or_default(),
            Unit::Function => BTreeSet::new(),
        };
        for n in std::iter::once(9u8).chain(10..=22) {
            let v = s.get(usize::from(n));
            if v == Val::Entry(n) || may.contains(&n) {
                continue;
            }
            if inner {
                if let Some(lost) = self.lost.last_mut() {
                    lost.insert(n);
                }
            } else {
                self.report.fail("abi", format!("{pc:#x}: leaves with r{n} changed"));
            }
        }
    }

    /// `jr r9`: the whole function returns here.
    pub(crate) fn returns(&mut self, pc: u32, s: &State, unit: Unit) {
        if let Unit::Site(i) = unit
            && !self.plan.ranges.get(i).is_some_and(|r| r.returns)
        {
            self.report.fail("abi", format!("{pc:#x}: returns from inside a function, stock did not return here"));
        }
        self.restored(pc, s, unit);
    }

    /// A transfer out of our code into stock that is not a call.
    pub(crate) fn leave(&mut self, pc: u32, to: u32, s: &State, unit: Unit, jump: bool) {
        self.guard.enter(pc, to, s, &mut self.report);
        if let Unit::Site(i) = unit
            && let Some(r) = self.plan.ranges.get(i)
            && (to == r.end || r.old_targets.contains(&to))
        {
            self.restored(pc, s, unit);
            return;
        }
        // The copy of displaced instructions jumps back behind the hook it came from.
        let behind = self.plan.ranges.iter().find(|r| r.kind == Kind::Function && r.end == to).map(|r| r.start);
        let behind = behind.or_else(|| self.plan.slot.iter().find(|h| h.function && h.at + h.len == to).map(|h| h.at));
        if jump
            && unit == Unit::Function
            && let Some(hook) = behind
        {
            self.runs_stock(hook);
            return;
        }
        if self.entry(to) {
            self.stock_calls.insert(to);
            self.runs_stock(to);
            self.restored(pc, s, unit);
            return;
        }
        self.report.fail(
            "branches",
            format!("{pc:#x}: goes to {to:#x}, not the module's code, not a stock entry, not the way back"),
        );
    }
}
