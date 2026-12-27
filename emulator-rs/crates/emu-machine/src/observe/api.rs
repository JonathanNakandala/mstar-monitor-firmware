//! The `Machine` methods of the observers: adding and reading watches, the register log, the bus trace and the executed set.

use super::{
    DEFAULT_HIT_CAP, Observed, RegUse, TraceRec, WATCH_NO_TICK, WATCH_READ, WATCH_WRITE, Watch, WatchAction, WatchHit,
};
use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};
use std::collections::BTreeMap;

impl Machine {
    /// Adds a watch on `start .. start + len` (`kinds` is `WATCH_READ | WATCH_WRITE` bits). Returns its id.
    ///
    /// # Errors
    /// `InvalidArgument` for an empty range or no kind.
    pub fn add_watch(&mut self, start: u32, len: u32, kinds: u8, action: WatchAction) -> EmuResult<u32> {
        self.add_watch_ex(start, len, kinds, action, 0, None)
    }

    /// As [`Machine::add_watch`] with `flags` (`WATCH_NO_TICK`) and a pc filter: only accesses of a block that starts
    /// in `pcs = (lo, hi)` (`lo <= pc < hi`) match. `WatchAction::Deny` takes stores only.
    ///
    /// # Errors
    /// `InvalidArgument` for an empty range, no kind, an unknown flag, or a deny watch that includes loads.
    pub fn add_watch_ex(
        &mut self,
        start: u32,
        len: u32,
        kinds: u8,
        action: WatchAction,
        flags: u8,
        pcs: Option<(u32, u32)>,
    ) -> EmuResult<u32> {
        if flags & !WATCH_NO_TICK != 0 || (action == WatchAction::Deny && kinds != WATCH_WRITE) {
            return Err(EmuError::InvalidArgument(
                "unknown watch flags, or a deny watch that is not store-only".into(),
            ));
        }
        if len == 0 || kinds & (WATCH_READ | WATCH_WRITE) == 0 || kinds & !(WATCH_READ | WATCH_WRITE) != 0 {
            return Err(EmuError::InvalidArgument("a watch needs a length and kinds 1 (read), 2 (write) or 3".into()));
        }
        let o = &mut self.obs;
        o.next_id += 1;
        if o.hit_cap == 0 {
            o.hit_cap = DEFAULT_HIT_CAP;
        }
        let id = o.next_id;
        o.watches.push(Watch { id, start, len, kinds, action, flags, pcs });
        o.refresh();
        Ok(id)
    }

    /// Removes a watch; true if it existed.
    pub fn remove_watch(&mut self, id: u32) -> bool {
        let before = self.obs.watches.len();
        self.obs.watches.retain(|w| w.id != id);
        self.obs.refresh();
        self.obs.watches.len() != before
    }

    /// The watches in the order added.
    #[must_use]
    pub fn watches(&self) -> &[Watch] {
        &self.obs.watches
    }

    /// Sets the most hits kept (older ones stay; hits past the cap are counted in `seq` only).
    pub fn set_watch_cap(&mut self, cap: usize) {
        self.obs.hit_cap = cap;
    }

    /// The recorded hits.
    #[must_use]
    pub fn watch_hits(&self) -> &[WatchHit] {
        &self.obs.hits
    }

    /// Total hits so far, including ones past the cap.
    #[must_use]
    pub fn watch_hit_count(&self) -> u64 {
        self.obs.hit_count()
    }

    /// Forgets the recorded hits (the sequence number goes on).
    pub fn clear_watch_hits(&mut self) {
        self.obs.hits.clear();
    }

    /// The hit that ended the last run, if a stop watch did (cleared when the next run starts).
    #[must_use]
    pub fn watch_stop(&self) -> Option<WatchHit> {
        self.obs.stopped
    }

    /// Turns the register access log on or off (turning it on keeps what was counted; see [`Machine::clear_register_log`]).
    pub fn set_register_log(&mut self, on: bool) {
        match (on, self.obs.reglog.is_some()) {
            (true, false) => self.obs.reglog = Some(BTreeMap::new()),
            (false, true) => self.obs.reglog = None,
            _ => {}
        }
        self.obs.refresh();
    }

    /// Per register address: reads, writes and the first pc (empty while the log is off).
    #[must_use]
    pub fn register_log(&self) -> BTreeMap<u32, RegUse> {
        self.obs.reglog.clone().unwrap_or_default()
    }

    /// The distinct accesses of the banked XC registers with the sub-bank selected at the time, seen while the
    /// register log was on. Selections are followed only while an observer is installed.
    #[must_use]
    pub fn xc_log(&self) -> Vec<crate::XcAccess> {
        self.obs.xc.seen.iter().copied().collect()
    }

    /// Empties the register log (it stays on if it was).
    pub fn clear_register_log(&mut self) {
        if let Some(log) = self.obs.reglog.as_mut() {
            log.clear();
        }
    }

    /// Starts the bus trace with room for `cap` records (0 stops it and drops the records).
    pub fn set_bus_trace(&mut self, cap: usize) {
        let o = &mut self.obs;
        (o.trace, o.trace_cap, o.trace_seq) = if cap == 0 { (None, 0, 0) } else { (Some(Vec::new()), cap, 0) };
        o.refresh();
    }

    /// The recorded register accesses, in order.
    #[must_use]
    pub fn bus_trace(&self) -> &[TraceRec] {
        self.obs.trace.as_deref().unwrap_or(&[])
    }

    /// Register accesses seen since the trace started, including ones past the cap (`dropped` is this minus the length).
    #[must_use]
    pub fn bus_trace_total(&self) -> u64 {
        self.obs.trace_seq
    }

    /// Puts the stack monitor in (or out with `None`).
    pub(crate) fn set_stack_monitor(&mut self, m: Option<Box<crate::stack::Monitor>>) {
        self.obs.stack = m;
        self.obs.refresh();
    }

    pub(crate) fn stack_monitor(&mut self) -> Option<&mut crate::stack::Monitor> {
        self.obs.stack.as_deref_mut()
    }

    /// Puts the data-cache checker in (or out with `None`).
    pub(crate) fn set_dcache(&mut self, d: Option<Box<crate::dcache::Monitor>>) {
        self.obs.dcache = d;
        self.obs.refresh();
    }

    pub(crate) fn dcache_monitor(&mut self) -> Option<&mut crate::dcache::Monitor> {
        self.obs.dcache.as_deref_mut()
    }

    /// Puts the trust recorder in (or out with `None`).
    pub(crate) fn set_trust(&mut self, t: Option<Box<crate::trust::Recorder>>) {
        self.obs.trust = t;
        self.obs.refresh();
    }

    pub(crate) fn take_trust(&mut self) -> Option<Box<crate::trust::Recorder>> {
        self.obs.trust.take()
    }

    /// Puts the patch-gate record in (or out with `None`).
    pub(crate) fn set_effects(&mut self, e: Option<Box<crate::effects::Effects>>) {
        self.obs.effects = e;
        self.obs.refresh();
    }

    pub(crate) fn effects(&self) -> Option<&crate::effects::Effects> {
        self.obs.effects.as_deref()
    }

    /// A snapshot was put back: the observers that follow calls drop what was in flight.
    pub(crate) fn observers_restored(&mut self) {
        if let Some(s) = self.obs.stack.as_mut() {
            s.restored(&self.cpu.r);
        }
        if let Some(t) = self.obs.trust.as_mut() {
            t.restored();
        }
        if let Some(d) = self.obs.dcache.as_mut() {
            d.restored();
        }
    }

    /// Whether the executed set is being collected (on by default).
    pub fn set_track_executed(&mut self, on: bool) {
        self.cpu.track_executed(on);
    }

    /// The executed `(address, raw bytes, length)` triples, sorted: `Cpu.executed` of the Python machine, filled when a
    /// block is translated (so it covers every instruction of every block entered, not only the ones that completed).
    #[must_use]
    pub fn executed_keys(&self) -> Vec<(u32, u32, u8)> {
        self.cpu.state().executed
    }

    /// The distinct executed addresses, sorted.
    #[must_use]
    pub fn executed_addresses(&self) -> Vec<u32> {
        let mut out: Vec<u32> = self.executed_keys().into_iter().map(|(a, _, _)| a).collect();
        out.dedup();
        out
    }

    /// Instruction budget of a device interrupt: the profile's, and never below [`crate::IRQ_BUDGET`].
    pub(crate) fn irq_budget(&self) -> u64 {
        self.board.interrupt.budget.max(crate::IRQ_BUDGET)
    }

    /// Runs the tick handler nested, observed if an observer is installed, for at most `budget` instructions.
    pub(crate) fn run_tick_handler(&mut self, budget: u64) -> EmuResult<()> {
        if self.timer.is_some() {
            return self.run_tick_handler_clocked(budget);
        }
        let ret = self.board.interrupt.return_address;
        if !self.obs.active {
            return self.cpu.run_nested(&mut self.map, ret, budget);
        }
        let phase = self.phase().name();
        self.obs.begin_block(self.board.interrupt.handler.unwrap_or(0), self.cpu.icount, phase);
        self.obs.set_tick(true);
        let mut mem = Observed { map: &mut self.map, obs: &mut self.obs };
        let result = self.cpu.run_nested(&mut mem, ret, budget);
        self.obs.set_tick(false);
        result
    }

    /// Instruction-level stop mode. Off (the default): a stop watch ends the run at the end of the whole
    /// block that holds the access, and the hit carries the block-start pc. On: the block ends right after the accessing
    /// instruction (`CpuMemory::stop_after_insn`), so `pc` is the next instruction and `icount` counts the instructions
    /// run, as the Python gdb target had it (it ran one-instruction blocks while a watch was armed). The hit's `pc` and
    /// `icount` stay those of the block start. Unlike one-instruction blocks, this keeps the trajectory of the plain
    /// run: the same blocks are translated and ticks land at the same boundaries; only the stopping block is cut short
    /// (the rest of it is translated afresh when the run goes on). Hits made by the tick handler stay block-granular.
    pub fn set_exact_watch_stop(&mut self, on: bool) {
        self.obs.exact = on;
    }

    /// Whether [`Machine::set_exact_watch_stop`] is on.
    #[must_use]
    pub fn exact_watch_stop(&self) -> bool {
        self.obs.exact
    }

    /// One block of the core, observed if an observer is installed.
    #[inline]
    pub(crate) fn step_observed(&mut self) -> EmuResult<()> {
        self.step_observed_with(false)
    }

    /// As [`Machine::step_observed`], forcing one instruction (`single`) or one block.
    pub(crate) fn step_observed_with(&mut self, single: bool) -> EmuResult<()> {
        if self.timer.is_some() {
            return self.step_clocked(single);
        }
        if !self.obs.active {
            return if single { self.cpu.step(&mut self.map) } else { self.cpu.step_block(&mut self.map) };
        }
        let phase = self.phase().name();
        self.obs.begin_block(self.cpu.pc, self.cpu.icount, phase);
        let mut mem = Observed { map: &mut self.map, obs: &mut self.obs };
        if single { self.cpu.step(&mut mem) } else { self.cpu.step_block(&mut mem) }
    }
}
