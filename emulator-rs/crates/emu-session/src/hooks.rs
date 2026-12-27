//! The hooks a request may install (phase 2): break points and instruction counters. One hook per address serves every role
//! that address has, so a break point and a counter can share an instruction. A hook only observes (it logs into the trace ring
//! and counts); stopping at a break point is done by the `run_until` loop at the top of a pass, where the pc is exact because
//! the CPU splits its blocks before a hooked address. A hook changes block boundaries, so the tick can be delivered a few
//! instructions earlier or later than in a run without hooks (documented in `docs/serve.md`).

use crate::proto::Failure;
use crate::trace::Ring;
use emu_aeon_exec::HookAction;
use emu_machine::Machine;
use serde_json::json;
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

/// Most break points a session keeps.
pub const MAX_BREAKS: usize = 32;
/// Most counters, and most addresses all counters cover together.
pub const MAX_COUNTERS: usize = 8;
const MAX_COUNTED: u32 = 1024;

/// What an address does.
#[derive(Default, Clone)]
pub(crate) struct Roles {
    /// A break point; the flag says whether `run_until` stops there.
    pub brk: Option<bool>,
    /// Indices of the counters that cover the address.
    pub counters: Vec<usize>,
    /// A temporary hook for a `pc` predicate of one `run_until`.
    pub temp: bool,
}

/// An instruction counter over `start .. start + len`.
pub(crate) struct Counter {
    pub name: String,
    pub start: u32,
    pub len: u32,
    pub calls: u64,
    pub insns: u64,
}

#[derive(Default)]
pub(crate) struct Table {
    pub roles: BTreeMap<u32, Roles>,
    pub counters: Vec<Counter>,
    /// The break point the last `run_until` stopped at: its hook must not log it a second time when the run goes on.
    pub silence: Option<u32>,
}

/// The hooks of a session.
#[derive(Default)]
pub struct Hooks {
    pub(crate) table: Rc<RefCell<Table>>,
}

impl Hooks {
    fn install(&self, m: &mut Machine, at: u32, ring: &Rc<RefCell<Ring>>) {
        let (table, ring) = (Rc::clone(&self.table), Rc::clone(ring));
        m.cpu.add_hook(
            at,
            Box::new(move |c, _| {
                let mut t = table.borrow_mut();
                let Some(roles) = t.roles.get(&at).cloned() else { return Ok(HookAction::Run) };
                for i in roles.counters {
                    if let Some(k) = t.counters.get_mut(i) {
                        k.insns += 1;
                        k.calls += u64::from(k.start == at);
                    }
                }
                if roles.brk.is_some() {
                    if t.silence == Some(at) {
                        t.silence = None;
                    } else {
                        ring.borrow_mut().push("break", json!({"pc": at, "icount": c.icount}));
                    }
                }
                Ok(HookAction::Run)
            }),
        );
    }

    /// Whether `at` may take a hook of ours: no firmware or machine hook is there (ours is fine).
    fn free(&self, m: &Machine, at: u32) -> Result<(), Failure> {
        if m.has_hook(at) && !self.table.borrow().roles.contains_key(&at) {
            return Err(Failure::new("refused", format!("{at:#x} already holds a firmware hook of the machine")));
        }
        Ok(())
    }

    /// Adds a role at `at` (checked first), installing the hook if the address had none.
    pub(crate) fn add(
        &self,
        m: &mut Machine,
        ring: &Rc<RefCell<Ring>>,
        at: u32,
        f: impl FnOnce(&mut Roles),
    ) -> Result<(), Failure> {
        self.free(m, at)?;
        let fresh = !self.table.borrow().roles.contains_key(&at);
        f(self.table.borrow_mut().roles.entry(at).or_default());
        if fresh {
            self.install(m, at, ring);
        }
        Ok(())
    }

    /// Drops a role at `at`; the hook goes when no role is left.
    pub(crate) fn drop_role(&self, m: &mut Machine, at: u32, f: impl FnOnce(&mut Roles)) {
        let mut t = self.table.borrow_mut();
        let Some(r) = t.roles.get_mut(&at) else { return };
        f(r);
        if r.brk.is_none() && r.counters.is_empty() && !r.temp {
            t.roles.remove(&at);
            drop(t);
            m.remove_hook(at);
        }
    }

    /// Puts every hook back (a DDC run of the host removes the hooks it set, which may be ours).
    pub(crate) fn reinstall(&self, m: &mut Machine, ring: &Rc<RefCell<Ring>>) {
        let at: Vec<u32> = self.table.borrow().roles.keys().copied().collect();
        for a in at {
            self.install(m, a, ring);
        }
    }

    /// The addresses holding a hook of the session (break points, counters and the temporary hooks of `run_until`).
    #[must_use]
    pub fn addresses(&self) -> Vec<u32> {
        self.table.borrow().roles.keys().copied().collect()
    }

    /// Break points, in address order, with their stop flag.
    #[must_use]
    pub fn breaks(&self) -> Vec<(u32, bool)> {
        self.table.borrow().roles.iter().filter_map(|(a, r)| r.brk.map(|s| (*a, s))).collect()
    }

    /// True if a break point with the stop flag is at `pc`.
    #[must_use]
    pub fn stops_at(&self, pc: u32) -> bool {
        self.table.borrow().roles.get(&pc).is_some_and(|r| r.brk == Some(true))
    }

    /// True if any hook of ours is at `pc` (break point or temporary).
    #[must_use]
    pub fn temp_at(&self, pc: u32) -> bool {
        self.table.borrow().roles.get(&pc).is_some_and(|r| r.temp)
    }

    /// Notes that the run stopped at the break point `pc` (its hook will not log it again).
    pub fn silence(&self, pc: u32) {
        self.table.borrow_mut().silence = Some(pc);
    }

    /// Forgets a silence that no longer applies (the pc is somewhere else).
    pub fn arm(&self, pc: u32) {
        let mut t = self.table.borrow_mut();
        if t.silence != Some(pc) {
            t.silence = None;
        }
    }

    /// Adds a counter; its limits are enforced here.
    pub(crate) fn add_counter(
        &self,
        m: &mut Machine,
        ring: &Rc<RefCell<Ring>>,
        (name, start, len): (&str, u32, u32),
    ) -> Result<(), Failure> {
        let (n, covered) = {
            let t = self.table.borrow();
            (t.counters.len(), t.counters.iter().map(|c| c.len).sum::<u32>())
        };
        if len == 0 || len > MAX_COUNTED || covered + len > MAX_COUNTED {
            return Err(Failure::bad(format!("counters cover at most {MAX_COUNTED} bytes together, each at least 1")));
        }
        if n >= MAX_COUNTERS || self.table.borrow().counters.iter().any(|c| c.name == name) {
            return Err(Failure::bad(format!("at most {MAX_COUNTERS} counters, with different names")));
        }
        let end = start.checked_add(len).ok_or_else(|| Failure::bad("the range wraps past 4 GiB"))?;
        for at in start..end {
            self.free(m, at)?;
        }
        self.table.borrow_mut().counters.push(Counter { name: name.to_owned(), start, len, calls: 0, insns: 0 });
        for at in start..end {
            self.add(m, ring, at, |r| r.counters.push(n))?;
        }
        Ok(())
    }

    /// Removes every counter (their indices would shift otherwise).
    pub(crate) fn clear_counters(&self, m: &mut Machine) {
        let ranges: Vec<(u32, u32)> = self.table.borrow().counters.iter().map(|c| (c.start, c.len)).collect();
        self.table.borrow_mut().counters.clear();
        for (s, l) in ranges {
            for at in s..s.saturating_add(l) {
                self.drop_role(m, at, |r| r.counters.clear());
            }
        }
    }
}
