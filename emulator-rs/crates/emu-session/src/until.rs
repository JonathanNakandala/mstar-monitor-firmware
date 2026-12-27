//! `run_until`: run the machine pass by pass (a pass is at most 64 instructions, the unit of the CPU's blocks) until a predicate
//! holds, a break point or a stopping watch is reached, or the budget is spent. The budget is mandatory (`ticks`,
//! `instructions`, or both), so the call always returns. The state is evaluated at the top of each pass, so a result is
//! exact to a pass for values and to the instruction for a pc (hooked addresses split the blocks).

use crate::loaded::{Loaded, MAX_INSNS, MAX_TICKS, record_json};
use crate::pred::{Pred, parse_list};
use crate::proto::{Args, Failure, Reply};
use emu_core::EmuError;
use emu_keys::Record;
use serde_json::{Value, json};

/// Why a call ended.
enum End {
    Pred(Vec<usize>),
    Break(u32),
    Watch(Vec<u32>),
    Budget(&'static str),
    HookStop,
    Fault(EmuError),
}

impl Loaded {
    fn budgets(a: &Args) -> Result<(Option<u32>, Option<u64>), Failure> {
        let (t, n) = (a.opt_u32("ticks")?, a.opt_u32("instructions")?);
        if t.is_none() && n.is_none() {
            return Err(Failure::bad(
                "run_until: a budget is required (ticks, instructions, or both): the call must return",
            ));
        }
        if t.is_some_and(|t| !(1..=MAX_TICKS).contains(&t)) || n.is_some_and(|n| n == 0 || u64::from(n) > MAX_INSNS) {
            return Err(Failure::bad(format!("budget: ticks 1 to {MAX_TICKS}, instructions 1 to {MAX_INSNS}")));
        }
        Ok((t, n.map(u64::from)))
    }

    fn matched(preds: &[Pred], rec: &Record, m: &emu_machine::Machine, start: &[Option<u32>]) -> Vec<usize> {
        let held = |(i, p): (usize, &Pred)| p.holds(p.sample(m, rec), start.get(i).copied().flatten()).then_some(i);
        preds.iter().enumerate().filter_map(held).collect()
    }

    /// `run_until`: `until` (any of the predicates), `ticks` and `instructions` (the budget).
    pub fn run_until(&mut self, a: &Args) -> Reply {
        let (max_ticks, max_insns) = Self::budgets(a)?;
        self.live()?;
        let preds = parse_list(a, self.m.xip())?;
        let on_halt = preds.contains(&Pred::Halt);
        let temps: Vec<u32> = preds.iter().filter_map(|p| if let Pred::Pc(x) = p { Some(*x) } else { None }).collect();
        for (done, at) in temps.iter().enumerate() {
            if let Err(e) = self.hooks.add(&mut self.m, &self.ring, *at, |r| r.temp = true) {
                // The temporary hooks of the earlier addresses go too (a refused setup changes nothing).
                for earlier in temps.iter().take(done) {
                    self.hooks.drop_role(&mut self.m, *earlier, |r| r.temp = false);
                }
                return Err(e);
            }
        }
        let start_rec = self.record()?;
        let start: Vec<Option<u32>> = preds.iter().map(|p| p.sample(&self.m, &start_rec)).collect();
        let (t0, i0) = (self.m.now().map_err(|e| self.fault(&e))?, self.m.cpu.icount);
        let end = self.pass_loop(&preds, &start, (t0, i0), (max_ticks, max_insns));
        for at in &temps {
            self.hooks.drop_role(&mut self.m, *at, |r| r.temp = false);
        }
        self.look();
        let record = self.record()?;
        let ticks = self.m.now().map_or(0, |n| n.wrapping_sub(t0));
        let body = |reason: &str, extra: Value| {
            let mut v = json!({"reason": reason, "instructions": record.icount - i0, "ticks": ticks, "record": record_json(&record)});
            if let (Some(o), Value::Object(e)) = (v.as_object_mut(), extra) {
                o.extend(e);
            }
            v
        };
        match end {
            End::Pred(ix) => Ok(body("predicate", json!({"matched": ix}))),
            End::Break(pc) => Ok(body("break", json!({"pc": pc}))),
            End::Watch(ids) => Ok(body("watch", json!({"watches": ids}))),
            End::Budget(which) => Ok(body("budget", json!({"budget": which}))),
            End::HookStop => Ok(body("hook_stop", json!({}))),
            End::Fault(e) => {
                let f = self.fault(&e);
                if on_halt && self.halted.is_some() {
                    return Ok(body("halt", json!({"message": e.to_string()})));
                }
                Err(f)
            }
        }
    }

    fn pass_loop(
        &mut self,
        preds: &[Pred],
        start: &[Option<u32>],
        (t0, i0): (u32, u64),
        cap: (Option<u32>, Option<u64>),
    ) -> End {
        let mut first = true;
        let wants_record = preds.iter().any(Pred::needs_record);
        self.hooks.arm(self.m.cpu.pc);
        loop {
            if let Err(e) = self.m.pass_top() {
                return End::Fault(e);
            }
            let stops = self.look();
            if !stops.is_empty() {
                return End::Watch(stops);
            }
            let pc = self.m.cpu.pc;
            if !first && self.hooks.stops_at(pc) {
                self.ring.borrow_mut().push("break", json!({"pc": pc, "icount": self.m.cpu.icount}));
                self.hooks.silence(pc);
                return End::Break(pc);
            }
            if !first && let Some(i) = preds.iter().position(|p| *p == Pred::Pc(pc)) {
                return End::Pred(vec![i]);
            }
            first = false;
            if !preds.is_empty() {
                let rec = if wants_record { self.record() } else { Ok(self.blank()) };
                let Ok(rec) = rec else { return End::Fault(EmuError::InvalidArgument("record".into())) };
                let hits = Self::matched(preds, &rec, &self.m, start);
                if !hits.is_empty() {
                    return End::Pred(hits);
                }
            }
            if let Some(t) = cap.0 {
                match self.m.now() {
                    Ok(now) if now.wrapping_sub(t0) >= t => return End::Budget("ticks"),
                    Err(e) => return End::Fault(e),
                    Ok(_) => {}
                }
            }
            if cap.1.is_some_and(|n| self.m.cpu.icount - i0 >= n) {
                return End::Budget("instructions");
            }
            match self.m.pass_body() {
                Err(e) => return End::Fault(e),
                Ok(false) => return End::HookStop,
                Ok(true) => {}
            }
        }
    }

    /// A record with no state (for predicates that read memory only).
    fn blank(&self) -> Record {
        Record { tick: 0, icount: self.m.cpu.icount, key: self.m.key(), ui: None, menu: None, page: None, focus: None }
    }
}
