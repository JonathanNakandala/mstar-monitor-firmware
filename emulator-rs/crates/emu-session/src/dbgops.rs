//! The ops of phase 2 that set up observation: `break`, `watch`, `counter`, `trace` and `drain`.

use crate::hooks::MAX_BREAKS;
use crate::loaded::Loaded;
use crate::proto::{Args, Failure, Reply};
use crate::trace::{MAX_CAPACITY, Ring};
use crate::watch::Kind;
use serde_json::{Value, json};

/// Code addresses a break point or a counter may name: DRAM and its uncached alias (where the application runs after the
/// loader) and the flash window (code executed in place). Register space and SRAM hold no code, anything else is unknown.
fn check_code(address: u32) -> Result<(), Failure> {
    let ok = address < 0x1000_0000
        || (0x8000_0000..0x9000_0000).contains(&address)
        || (0xc000_0000..0xc100_0000).contains(&address);
    if ok {
        Ok(())
    } else {
        Err(Failure::new("refused", format!("{address:#010x}: not a code address (unknown means protected)")))
    }
}

fn action<'a>(a: &Args<'a>) -> Result<&'a str, Failure> {
    a.opt_str("action")?.map_or(Ok("list"), Ok)
}

impl Loaded {
    /// `break`: `action` `set` (`pc`, optional `stop`, default true), `clear` (`pc`), `clear_all` or `list`. A break point is a
    /// hook: it logs `break` events into the trace ring whenever the pc gets there; with `stop` a `run_until` ends there too.
    pub fn break_op(&mut self, a: &Args) -> Reply {
        match action(a)? {
            "set" => {
                let pc = a.u32("pc")?;
                check_code(pc)?;
                let stop = a.opt_bool("stop")?.unwrap_or(true);
                if self.hooks.breaks().len() >= MAX_BREAKS && !self.hooks.breaks().iter().any(|b| b.0 == pc) {
                    return Err(Failure::bad(format!("{MAX_BREAKS} break points at most")));
                }
                self.hooks.add(&mut self.m, &self.ring, pc, |r| r.brk = Some(stop))?;
            }
            "clear" => self.hooks.drop_role(&mut self.m, a.u32("pc")?, |r| r.brk = None),
            "clear_all" => {
                for (pc, _) in self.hooks.breaks() {
                    self.hooks.drop_role(&mut self.m, pc, |r| r.brk = None);
                }
            }
            "list" => {}
            o => return Err(Failure::bad(format!("action: {o:?} is not set, clear, clear_all or list"))),
        }
        let list: Vec<Value> = self.hooks.breaks().iter().map(|(pc, stop)| json!({"pc": pc, "stop": stop})).collect();
        Ok(json!({"breaks": list}))
    }

    /// `watch`: `action` `set` (`address`, `length`, `kind` read, write, rw or change; optional `stop`), `clear` (`watch`: the id),
    /// `clear_all` or `list`. RAM only, by the rule of `mem`.
    pub fn watch_op(&mut self, a: &Args) -> Reply {
        let mut made = None;
        match action(a)? {
            "set" => {
                if self.capture.as_ref().is_some_and(crate::capture::Capture::is_cell) {
                    return Err(Failure::new(
                        "unsupported",
                        "this board's OSD capture uses the watch: load with osd off",
                    ));
                }
                let range = (a.u32("address")?, a.opt_u32("length")?.unwrap_or(4));
                let kind = Kind::parse(a.opt_str("kind")?.unwrap_or("write"))?;
                made = Some(self.watches.set(&mut self.m, range, kind, a.opt_bool("stop")?.unwrap_or(false))?);
            }
            "clear" => {
                if !self.watches.clear(&mut self.m, a.u32("watch")?) {
                    return Err(Failure::bad("no watch with this id"));
                }
            }
            "clear_all" => {
                for id in self.watches.ids() {
                    self.watches.clear(&mut self.m, id);
                }
            }
            "list" => {}
            o => return Err(Failure::bad(format!("action: {o:?} is not set, clear, clear_all or list"))),
        }
        Ok(json!({"id": made, "watches": self.watches.list()}))
    }

    /// `counter`: `action` `set` (`name`, `address`, `length`: counts the calls, hits of the first address, and the
    /// instructions executed at the addresses of the range), `read` (all, with their counts), `reset` (counts to zero) or
    /// `clear_all`. This is what earlier work did with one hook per address.
    pub fn counter_op(&mut self, a: &Args) -> Reply {
        match action(a)? {
            "set" => {
                let (name, address, length) = (a.str("name")?, a.u32("address")?, a.u32("length")?);
                check_code(address)?;
                self.hooks.add_counter(&mut self.m, &self.ring, (name, address, length))?;
            }
            "reset" => self.hooks.table.borrow_mut().counters.iter_mut().for_each(|c| (c.calls, c.insns) = (0, 0)),
            "clear_all" => self.hooks.clear_counters(&mut self.m),
            "read" | "list" => {}
            o => return Err(Failure::bad(format!("action: {o:?} is not set, read, reset or clear_all"))),
        }
        let t = self.hooks.table.borrow();
        let list: Vec<Value> = t
            .counters
            .iter()
            .map(|c| json!({"name": c.name, "address": c.start, "length": c.len, "calls": c.calls, "instructions": c.insns}))
            .collect();
        Ok(json!({"counters": list}))
    }

    /// `trace`: optional `capacity` (1 to 65,536 events); the ring's state.
    pub fn trace(&mut self, a: &Args) -> Reply {
        if let Some(c) = a.opt_u32("capacity")? {
            if !(1..=MAX_CAPACITY as u32).contains(&c) {
                return Err(Failure::bad(format!("capacity: 1 to {MAX_CAPACITY}")));
            }
            self.ring.borrow_mut().set_capacity(c as usize);
        }
        let r: std::cell::Ref<Ring> = self.ring.borrow();
        Ok(json!({"capacity": r.capacity(), "pending": r.len()}))
    }

    /// `drain`: the events waiting in the ring (the oldest `max`, default all), removed. `truncated` says events were lost
    /// since the last drain (the ring was full, or a block made more watch hits than the machine keeps).
    pub fn drain(&mut self, a: &Args) -> Reply {
        self.look();
        let max = a.opt_u32("max")?.map(|m| m as usize);
        Ok(self.ring.borrow_mut().drain(max))
    }
}
