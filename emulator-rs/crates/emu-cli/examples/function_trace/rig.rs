//! The machine rig: hooks, one traced call, stack rules.
use crate::input::{MMIO, Vector, err};
use anyhow::{Result, bail};
use emu_aeon_exec::spr::SR;
use emu_machine::{Delivery, Machine};
use serde_json::{Value, json};
use std::cell::Cell;
use std::rc::Rc;

#[derive(Default)]
pub(crate) struct Outcome {
    pub(crate) steps: u64,
    pub(crate) r3: u32,
    pub(crate) events: Vec<Value>,
    pub(crate) highwater: u32,
    pub(crate) frame: u32,
    pub(crate) stack: Vec<Value>,
    pub(crate) abi: Vec<String>,
    pub(crate) fault: Option<String>,
    pub(crate) in_ranges: u64,
    pub(crate) ticked: bool,
    pub(crate) handler_fault: bool,
    pub(crate) handler_unclean: bool,
}

pub(crate) struct Rig {
    pub(crate) m: Machine,
    pub(crate) mode: Delivery,
    pub(crate) snap: Vec<u8>,
    pub(crate) stub_hits: Rc<Cell<u64>>,
}

impl Rig {
    pub(crate) fn call(&mut self, v: &Vector, inject: Option<u64>) -> Result<Outcome> {
        self.m.restore(&self.snap).map_err(err)?;
        self.m.set_interrupt_delivery(self.mode);
        for (a, old, new) in &v.pokes {
            if !old.is_empty() && &self.m.read_memory(*a, old.len()).map_err(err)? != old {
                bail!("{}: poke at {a:#x}: not the guarded bytes", v.name);
            }
            self.m.write_memory(*a, new).map_err(err)?;
        }
        for (a, b) in &v.mem {
            self.m.write_memory(*a, b).map_err(err)?;
        }
        for (slot, x) in self.m.cpu.r.iter_mut().skip(3).zip(&v.args) {
            *slot = *x;
        }
        self.m.cpu.r[9] = Machine::CALL_RETURN;
        self.m.cpu.pc = v.entry;
        self.m.cpu.next_event = self.m.cpu.icount + 1_000_000_000;
        self.m.clear_watch_hits();
        let entry = self.m.cpu.r;
        let sp = entry[1];
        let stack = sp.wrapping_sub(0x4000)..sp.wrapping_add(0x200);
        let inside = |pc: u32| v.ranges.iter().any(|(lo, hi)| pc >= *lo && pc < *hi);
        let s0 = self.stub_hits.get();
        let mut out = Outcome::default();
        let mut min_sp = sp;
        let mut min_own = sp;
        // buffers the current callee may write, and the r1 the function had at that call
        let mut call_sp = sp;
        let mut buffers: Vec<(u32, u32)> = vec![];
        let mut waiting: Option<(u32, [u32; 32])> = None;
        let mut quiet = false;
        while self.m.cpu.pc != Machine::CALL_RETURN {
            if out.steps > v.limit {
                out.fault = Some(format!("no return within {} steps (pc {:#x})", v.limit, self.m.cpu.pc));
                break;
            }
            if Some(out.steps) == inject && !out.ticked {
                let (pc, regs, sr, flag) = (self.m.cpu.pc, self.m.cpu.r, self.m.cpu.sprs.get(SR), self.m.cpu.f);
                out.ticked = true;
                if self.mode == Delivery::Nested {
                    if self.m.tick().is_err() {
                        out.handler_fault = true;
                        self.m.cpu.pc = pc;
                        self.m.cpu.r = regs;
                        self.m.cpu.f = flag;
                        self.m.cpu.sprs.set(SR, sr);
                    }
                    out.handler_unclean = self.m.cpu.r != regs || self.m.cpu.pc != pc;
                    self.m.clear_watch_hits();
                } else {
                    self.m.tick().map_err(err)?;
                    waiting = Some((pc, regs));
                    quiet = true;
                }
                // `tick` arms the next natural tick one period on; a long function would take it and its handler's
                // accesses would be in the trace. The injected tick stays the only one.
                self.m.cpu.next_event = self.m.cpu.icount + 1_000_000_000;
            }
            let pc = self.m.cpu.pc;
            let r1 = self.m.cpu.r[1];
            match self.m.step_insn() {
                Ok(true) => {}
                Ok(false) => bail!("{}: a hook stopped the step", v.name),
                Err(e) => {
                    out.fault = Some(format!("{e} (pc {pc:#x})"));
                    break;
                }
            }
            out.steps += 1;
            if quiet {
                self.m.clear_watch_hits();
                if let Some((wpc, regs)) = waiting
                    && self.m.cpu.pc == wpc
                    && self.m.cpu.r[1] == regs[1]
                    && self.stub_hits.get() > s0
                {
                    out.handler_unclean = self.m.cpu.r != regs;
                    waiting = None;
                    quiet = false;
                }
                continue;
            }
            let own = inside(pc);
            out.in_ranges += u64::from(own);
            for h in self.m.watch_hits() {
                let (a, n) = (h.addr, u32::from(h.size));
                if MMIO.contains(&a) {
                    out.events.push(json!([if h.write { "MW" } else { "MR" }, a, n, h.value]));
                } else if stack.contains(&a) {
                    if h.write && own && (a < r1 || a + n > sp) {
                        let kind = if a < r1 { "store below r1" } else { "store into the caller's frame" };
                        out.stack.push(json!({"kind": kind, "pc": pc, "addr": a, "r1": r1, "entry_sp": sp}));
                    }
                    if h.write
                        && !own
                        && a + n > call_sp
                        && a < sp
                        && !buffers.iter().any(|(lo, hi)| a >= *lo && a + n <= *hi)
                    {
                        out.stack.push(json!({"kind": "callee store into the function's frame", "pc": pc, "addr": a, "call_sp": call_sp, "entry_sp": sp}));
                    }
                } else {
                    out.events.push(json!([if h.write { "W" } else { "R" }, a, n, h.value]));
                }
            }
            self.m.clear_watch_hits();
            let (next, nr1) = (self.m.cpu.pc, self.m.cpu.r[1]);
            min_sp = min_sp.min(nr1);
            if own && inside(next) {
                min_own = min_own.min(nr1);
            }
            if own && !inside(next) && next != Machine::CALL_RETURN {
                call_sp = nr1;
                buffers.clear();
                if let Some(c) = v.callees.get(&next) {
                    let mut args = vec![];
                    for i in 0..c.nargs {
                        let raw = if i < 6 {
                            self.m.cpu.r[3 + i]
                        } else {
                            let b = self.m.read_memory(nr1 + 4 * (i as u32 - 6), 4).map_err(err)?;
                            u32::from_le_bytes([b[0], b[1], b[2], b[3]])
                        };
                        if let Some(len) = c.ptr.get(&i) {
                            let b = self.m.read_memory(raw, *len as usize).map_err(err)?;
                            let shown = if stack.contains(&raw) { Value::from("stack") } else { Value::from(raw) };
                            args.push(json!([shown, b.iter().map(|x| format!("{x:02x}")).collect::<String>()]));
                            buffers.push((raw, raw + len));
                        } else {
                            args.push(Value::from(raw));
                        }
                    }
                    if let Some((p, n)) = c.writes {
                        let at = |i: usize| self.m.cpu.r.get(3 + i).copied().unwrap_or(0);
                        let (lo, hi) = (at(p), at(p).saturating_add(at(n)));
                        // only inside the caller's frame: a copy that runs past it stays a violation
                        if lo >= nr1 && hi <= sp {
                            buffers.push((lo, hi));
                        }
                    }
                    if c.nargs > 6 {
                        buffers.push((nr1, nr1 + 4 * (c.nargs as u32 - 6)));
                    }
                    out.events.push(json!(["C", next, args]));
                } else {
                    out.events.push(json!(["C?", next]));
                }
            }
        }
        let r = self.m.cpu.r;
        out.r3 = r[3];
        out.highwater = sp.wrapping_sub(min_sp);
        out.frame = sp.wrapping_sub(min_own);
        if out.fault.is_none() {
            if r[1] != sp {
                out.abi.push(format!("r1 {:#x} != {sp:#x}", r[1]));
            }
            for i in 10..=22 {
                if r[i] != entry[i] {
                    out.abi.push(format!("r{i} {:#x} != {:#x}", r[i], entry[i]));
                }
            }
        }
        Ok(out)
    }
}
