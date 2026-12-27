//! The running scenario: served bytes, latches, the paged window, the timeline and the access log. One owner, shared by
//! the register rule (serves loads and sees stores) and the machine (delivers ticks, reads the log).

use super::latch::Latch;
use super::log::AccessLog;
use super::plan::{Origin, Phase, Plan};
use emu_bus::LatchView;
use std::collections::{BTreeMap, BTreeSet};

/// What the machine must do after a tick.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Requests {
    /// Detach the `DisplayPort` signal overlay.
    pub detach_dp: bool,
}

/// A scenario running on a machine.
pub struct Core {
    plan: Plan,
    owned: BTreeSet<u32>,
    served: BTreeMap<u32, (u8, usize)>,
    masks: BTreeMap<u32, u8>,
    seeds: BTreeMap<u32, (u8, usize)>,
    latches: Vec<Latch>,
    tick: u32,
    next: usize,
    rearm: Option<u32>,
    rearm_events: bool,
    rearm_arms: Vec<(usize, u32)>,
    next_rearm: u32,
    origin: u32,
    log: AccessLog,
    requests: Requests,
}

impl Core {
    /// Starts `plan` at tick 0. With `rearm` the flag latches armed by the last plug are armed again every that many
    /// ticks (a source repeats its InfoFrames); without it they are armed once, as in the design. With `rearm_events` the
    /// event latches (the `0x8888` event word, status events) are armed again too, which a stable real source would not do
    /// (an experiment for firmware paths that need a pending event while the window is on the port).
    #[must_use]
    pub fn new(plan: Plan, rearm: Option<u32>, rearm_events: bool) -> Self {
        let owned = plan.owned().into_iter().collect();
        let latches = plan.latches.iter().cloned().map(Latch::new).collect();
        let initial = plan.initial.clone();
        let masks = plan.masks.iter().copied().collect();
        let seeds = plan.seeds.iter().map(|s| (s.0, (s.1, s.2))).collect();
        let mut core = Self {
            plan,
            owned,
            served: BTreeMap::new(),
            masks,
            seeds,
            latches,
            tick: 0,
            next: 0,
            rearm,
            rearm_events,
            rearm_arms: Vec::new(),
            next_rearm: 0,
            origin: 0,
            log: AccessLog::default(),
            requests: Requests::default(),
        };
        core.apply(&initial);
        core
    }

    fn apply(&mut self, phase: &Phase) {
        if phase.clear_latches {
            self.latches.iter_mut().for_each(Latch::clear);
            self.rearm_arms.clear();
        }
        for (addr, value, origin) in &phase.bytes {
            self.served.insert(*addr, (*value, *origin));
        }
        for arm in &phase.arms {
            let Some(i) = self.latches.iter().position(|l| l.def.addr == arm.addr) else { continue };
            if let Some(l) = self.latches.get_mut(i) {
                l.arm(arm.bits);
                if self.rearm_events || (l.def.ack_addr.is_none() && matches!(l.def.ack, super::plan::Ack::ClearOnes)) {
                    self.rearm_arms.push((i, arm.bits));
                }
            }
        }
        if phase.detach_dp {
            for a in &self.plan.dp_bytes {
                self.served.remove(a);
            }
        }
        self.requests.detach_dp |= phase.detach_dp;
    }

    /// The plan.
    #[must_use]
    pub fn plan(&self) -> &Plan {
        &self.plan
    }

    /// Ticks delivered so far.
    #[must_use]
    pub fn tick(&self) -> u32 {
        self.tick
    }

    /// The access log.
    #[must_use]
    pub fn log(&self) -> &AccessLog {
        &self.log
    }

    /// Mutable access log (a test clears it between phases).
    pub fn log_mut(&mut self) -> &mut AccessLog {
        &mut self.log
    }

    /// Bits pending on the latch whose first byte is `addr`.
    #[must_use]
    pub fn pending(&self, addr: u32) -> Option<u32> {
        self.latches.iter().find(|l| l.def.addr == addr).map(Latch::pending)
    }

    /// Owned bytes the firmware never touched so far, with the spec register each stands for (a row value nobody read is
    /// a hint that the firmware stopped before the code that uses it).
    #[must_use]
    pub fn never_read(&self) -> Vec<(u32, String)> {
        let name = |addr: u32| -> usize {
            self.latches
                .iter()
                .find(|l| l.covers(addr) || l.acks_at(addr))
                .map(|l| l.def.origin)
                .or_else(|| self.served.get(&addr).map(|s| s.1))
                .or_else(|| {
                    self.plan.schedule.iter().flat_map(|(_, p)| p.bytes.iter()).find(|b| b.0 == addr).map(|b| b.2)
                })
                .or_else(|| self.plan.paged.as_ref().filter(|p| p.covers(addr)).map(|p| p.origin_of(addr)))
                .or_else(|| self.plan.varying.iter().find(|v| addr == v.addr || addr == v.addr + 1).map(|v| v.origin))
                .unwrap_or(0)
        };
        let log = self.log.entries();
        self.owned
            .iter()
            .filter(|a| !log.contains_key(a) && !self.plan.listed.iter().any(|l| l.0 == **a))
            .map(|a| (*a, self.plan.origins.get(name(*a)).map_or_else(String::new, |o| o.register.clone())))
            .collect()
    }

    /// Every byte the scenario answers (the register file lists them as special so strict mode accepts them).
    #[must_use]
    pub fn owned(&self) -> Vec<u32> {
        self.owned.iter().copied().collect()
    }

    /// Sets the machine time (the tick word) at which the scenario started; `advance_to` takes times since then.
    pub fn set_origin(&mut self, now: u32) {
        self.origin = now;
    }

    /// The machine time at which the scenario started.
    #[must_use]
    pub fn origin_time(&self) -> u32 {
        self.origin
    }

    /// One virtual tick (a test's clock): see [`Core::advance_to`].
    pub fn on_tick(&mut self) -> Requests {
        self.advance_to(self.tick.wrapping_add(1))
    }

    /// Moves the scenario clock to `elapsed` ticks since the start: runs the timeline phases due, re-arms the packet
    /// flags once per period passed, and returns what the machine must do. A clock that moves in jumps (the delay skips
    /// of the boot) runs every phase it passed, in order.
    pub fn advance_to(&mut self, elapsed: u32) -> Requests {
        self.tick = elapsed;
        while let Some((at, phase)) = self.plan.schedule.get(self.next).cloned() {
            if at > self.tick {
                break;
            }
            self.next += 1;
            self.apply(&phase);
        }
        if let Some(period) = self.rearm.filter(|p| *p > 0) {
            while self.next_rearm.max(period) <= self.tick {
                self.next_rearm = self.next_rearm.max(period) + period;
                for (i, bits) in self.rearm_arms.clone() {
                    if let Some(l) = self.latches.get_mut(i) {
                        l.arm(bits);
                    }
                }
            }
        }
        std::mem::take(&mut self.requests)
    }

    fn origin(&self, index: usize) -> Origin {
        self.plan.origins.get(index).cloned().unwrap_or_else(|| Origin {
            register: "?".to_owned(),
            row: String::new(),
            tag: crate::inputsignal::Tag::U,
        })
    }

    fn byte(&mut self, addr: u32, latch: &dyn LatchView) -> Option<(u8, usize)> {
        if let Some(l) = self.latches.iter().find(|l| l.covers(addr)) {
            return Some((l.byte(addr), l.def.origin));
        }
        if let Some(p) = self.plan.paged.as_ref().filter(|p| p.covers(addr)) {
            let page = super::plan::PagedDef::page(latch.latched(p.select, 1) as u8);
            return Some((p.read(addr, page), p.origin_of(addr)));
        }
        if let Some(v) = self.plan.varying.iter().find(|v| addr == v.addr || addr == v.addr + 1) {
            let second = self.tick / v.half_period.max(1) % 2 == 1;
            let value = v.base.wrapping_add(if second { v.delta } else { 0 });
            return Some(((value >> (8 * (addr - v.addr))) as u8, v.origin));
        }
        if let Some(&(value, origin)) = self.served.get(&addr) {
            let mask = self.masks.get(&addr).copied().unwrap_or(0xFF);
            if mask == 0xFF {
                return Some((value, origin));
            }
            return Some((value & mask | latch.latched(addr, 1) as u8 & !mask, origin));
        }
        self.seeds.get(&addr).copied()
    }

    /// A load of `size` bytes at `addr`: `None` if no byte of it belongs to the scenario (the latch answers), else the
    /// value with scenario bytes where the scenario has them and latched bytes elsewhere. Logs each scenario byte.
    pub fn read(&mut self, addr: u32, size: u32, latch: &dyn LatchView) -> Option<u32> {
        if !(0..size).any(|i| self.owned.contains(&addr.wrapping_add(i))) {
            return None;
        }
        let mut value = 0u32;
        for i in 0..size {
            let a = addr.wrapping_add(i);
            let b = if let Some((b, origin)) = self.byte(a, latch) {
                let o = self.origin(origin);
                self.log.read(a, &o, self.tick);
                b
            } else {
                if let Some((_, origin)) = self.plan.listed.iter().find(|l| l.0 == a) {
                    let o = self.origin(*origin);
                    self.log.read_listed(a, &o, self.tick);
                }
                latch.latched(a, 1) as u8
            };
            value |= u32::from(b) << (8 * i);
        }
        Some(value)
    }

    /// A store of `size` bytes at `addr` (already latched by the register file): latches take their acknowledges, and a
    /// register that had a spec default now holds what the firmware wrote.
    pub fn write(&mut self, addr: u32, size: u32, value: u32) {
        for i in 0..size {
            let a = addr.wrapping_add(i);
            self.seeds.remove(&a);
            let v = (value >> (8 * i)) as u8;
            let hit: Vec<usize> = (0..self.latches.len()).collect();
            for k in hit {
                let took = self.latches.get_mut(k).is_some_and(|l| l.store(a, v));
                if took {
                    let o = self.origin(self.latches.get(k).map_or(0, |l| l.def.origin));
                    self.log.write(a, &o, self.tick);
                }
            }
        }
    }
}
