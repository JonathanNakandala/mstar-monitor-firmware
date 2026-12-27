//! Applying events to the machine: one implementation for every board. The board's `events` group says what an event
//! does; the schedule says when; this file does it, at the tick boundary (`Machine::tick`) or at the top of a run pass
//! (`Machine::pass_top`), so the result depends only on the machine state and the schedule.

use super::runtime::{EventRuntime, Fired};
use super::schedule::{Clock, Entry, Schedule};
use crate::board::{Cited, Effect, KeyOp, Mode, Order};
use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};
use emu_devices::inputsignal::displayport_4k60;
use std::collections::BTreeMap;
use std::rc::Rc;

/// Rows of an entry as overlay rows.
fn custom_rows(rows: &[(u32, u8)]) -> Vec<emu_devices::inputsignal::Row> {
    let row = |r: &(u32, u8)| emu_devices::inputsignal::Row {
        address: r.0,
        value: r.1,
        tag: emu_devices::inputsignal::Tag::I,
        what: "source row (emu.events/1 entry rows)",
    };
    rows.iter().map(row).collect()
}

fn bytes_of(value: u32, width: u8, order: Order) -> Vec<u8> {
    let n = usize::from(width);
    match order {
        Order::Little => value.to_le_bytes().iter().copied().take(n).collect(),
        Order::Big => value.to_be_bytes().iter().skip(4 - n).copied().collect(),
    }
}

impl Machine {
    /// Attaches a schedule: from now on its events are applied when their time comes. The count of each entry runs from
    /// this call (virtual ticks of the tick word, executed instructions). Replaces an earlier schedule; what events posted
    /// without one left behind (level bytes, sequences, the DDC FIFO) stays.
    ///
    /// # Errors
    /// `InvalidArgument` if an entry names an event this board does not define, or waits on ticks and the board has no
    /// tick word.
    pub fn attach_events(&mut self, schedule: &Schedule) -> EmuResult<()> {
        for (i, e) in schedule.entries().iter().enumerate() {
            if !self.board.events.events.contains_key(&e.event) {
                return Err(EmuError::InvalidArgument(format!(
                    "board {}: schedule entry {i}: no event {:?} (known: {})",
                    self.board.id,
                    e.event,
                    self.board.events.names().join(", ")
                )));
            }
        }
        let uses_ticks = schedule.entries().iter().any(|e| e.clock == Clock::Ticks);
        let time = if uses_ticks { self.now()? } else { self.now().unwrap_or(0) };
        self.remove_fifo_hook();
        let mut rt = EventRuntime::new(schedule, time, self.cpu.icount);
        match self.events.take().filter(|old| old.posted) {
            Some(old) => (rt.level, rt.fifo) = (old.level, old.fifo),
            None => self.seqs.borrow_mut().clear(),
        }
        self.events = Some(rt);
        self.install_fifo_hook();
        self.refresh_overlay();
        Ok(())
    }

    /// Takes the schedule off; level bytes it set stop reading back.
    pub fn detach_events(&mut self) {
        self.remove_fifo_hook();
        self.events = None;
        self.seqs.borrow_mut().clear();
        self.refresh_overlay();
    }

    /// The attached schedule, fired entries included; `None` without one (posted events alone are not a schedule).
    #[must_use]
    pub fn attached_schedule(&self) -> Option<Schedule> {
        self.events.as_ref().filter(|rt| !rt.posted).map(EventRuntime::schedule)
    }

    /// [`Machine::restore`] for a caller that goes between timelines: `schedule` is what [`Machine::attached_schedule`]
    /// gave when the snapshot was taken. A snapshot holds only the cursors of a schedule, so that schedule is attached
    /// (or the present one taken off) before the restore. On an error the machine is as it was.
    ///
    /// # Errors
    /// As [`Machine::restore`] and [`Machine::attach_events`].
    pub fn restore_with_schedule(&mut self, data: &[u8], schedule: Option<&Schedule>) -> EmuResult<()> {
        let now = self.attached_schedule();
        if now.is_none() && schedule.is_none() {
            return self.restore(data);
        }
        let before = self.snapshot();
        let result = self.swap_schedule(schedule).and_then(|()| self.restore(data));
        if result.is_err() {
            self.swap_schedule(now.as_ref())?;
            self.restore(&before)?;
        }
        result
    }

    fn swap_schedule(&mut self, schedule: Option<&Schedule>) -> EmuResult<()> {
        if let Some(s) = schedule {
            return self.attach_events(s);
        }
        if self.attached_schedule().is_some() {
            self.detach_events();
        }
        Ok(())
    }

    /// The events applied so far, in order.
    #[must_use]
    pub fn events_fired(&self) -> Vec<Fired> {
        self.events.as_ref().map(|e| e.fired.clone()).unwrap_or_default()
    }

    /// Entries not yet applied.
    #[must_use]
    pub fn events_pending(&self) -> usize {
        self.events.as_ref().map_or(0, EventRuntime::pending)
    }

    /// Posts one named event now (outside any schedule), as a scenario or test would. No schedule needs to be attached: an
    /// effect that lasts (level bytes, a sequence, a DDC message) starts the event state it lives in (`trailer`).
    ///
    /// # Errors
    /// `InvalidArgument` for an event the board does not define; a failed write.
    pub fn post_event(&mut self, name: &str) -> EmuResult<()> {
        let at = self.cpu.icount;
        self.apply_named(name, Clock::Insns, at, None)
    }

    /// As [`Machine::post_event`] for an event with a `ddc` effect, delivering `payload` (the DDC data after the length
    /// byte) instead of the profile's.
    ///
    /// # Errors
    /// As [`Machine::post_event`]; a payload that does not fit the receive FIFO.
    pub fn post_ddc(&mut self, name: &str, payload: &[u8]) -> EmuResult<()> {
        let at = self.cpu.icount;
        self.apply_named(name, Clock::Insns, at, Some(payload))
    }

    /// The key byte the PM read hook returns.
    #[must_use]
    pub fn key(&self) -> u32 {
        self.key.get()
    }

    /// Sets the key byte (what [`Session::set_key`](crate::Session::set_key) does).
    pub fn set_key(&self, key: u32) {
        self.key.set(key);
    }

    pub(crate) fn key_cell(&self) -> Rc<std::cell::Cell<u32>> {
        Rc::clone(&self.key)
    }

    /// The overlay the register file reads: the signal rows, then the level bytes of the events over them.
    pub(crate) fn refresh_overlay(&mut self) {
        self.overlay_with(&BTreeMap::new());
    }

    /// Called after each delivered tick.
    pub(crate) fn events_tick(&mut self) -> EmuResult<()> {
        let waiting = self.events.as_ref().filter(|rt| rt.pending() > 0);
        let Some(origin) = waiting.map(|rt| rt.origin_time) else { return Ok(()) };
        let elapsed = u64::from(self.now()?.wrapping_sub(origin));
        let due = self.events.as_mut().map(|rt| rt.due(Clock::Ticks, elapsed)).unwrap_or_default();
        self.apply_due(due)
    }

    /// Called at the top of a run pass: instruction-count entries.
    pub(crate) fn events_poll(&mut self) -> EmuResult<()> {
        let icount = self.cpu.icount;
        let Some(rt) = self.events.as_mut() else { return Ok(()) };
        let due = rt.due(Clock::Insns, icount.saturating_sub(rt.origin_icount));
        self.apply_due(due)
    }

    fn apply_due(&mut self, due: Vec<Entry>) -> EmuResult<()> {
        for e in due {
            self.apply_entry(&e)?;
        }
        Ok(())
    }

    /// One due entry: an entry with `rows` attaches those rows where its event's signal effect would attach the fixed set.
    fn apply_entry(&mut self, e: &Entry) -> EmuResult<()> {
        self.apply_with(&e.event, (e.clock, e.at), e.payload.as_deref(), e.rows.as_deref())
    }

    fn apply_named(&mut self, name: &str, clock: Clock, at: u64, payload: Option<&[u8]>) -> EmuResult<()> {
        self.apply_with(name, (clock, at), payload, None)
    }

    fn apply_with(
        &mut self,
        name: &str,
        (clock, at): (Clock, u64),
        payload: Option<&[u8]>,
        rows: Option<&[(u32, u8)]>,
    ) -> EmuResult<()> {
        let board = Rc::clone(&self.board);
        let def = board.events.events.get(name).ok_or_else(|| {
            EmuError::InvalidArgument(format!(
                "board {} has no event {name:?} (known: {})",
                board.id,
                board.events.names().join(", ")
            ))
        })?;
        for Cited { effect, .. } in &def.effects {
            self.apply_effect(effect, payload, rows)?;
        }
        let icount = self.cpu.icount;
        if let Some(rt) = self.events.as_mut() {
            rt.fired.push(Fired { event: name.to_owned(), clock, at, icount });
        }
        Ok(())
    }

    fn apply_effect(&mut self, effect: &Effect, payload: Option<&[u8]>, rows: Option<&[(u32, u8)]>) -> EmuResult<()> {
        match effect {
            Effect::Signal { attach, set } => {
                if *attach {
                    debug_assert_eq!(set, "displayport_4k60");
                    match rows {
                        Some(rows) => self.attach_signal(&custom_rows(rows)),
                        None => self.attach_signal(&displayport_4k60()),
                    }
                } else {
                    self.detach_signal();
                }
            }
            Effect::Write { address, value, width, order, mode } => {
                let bytes = bytes_of(*value, *width, *order);
                match mode {
                    Mode::Once => self.write_memory(*address, &bytes)?,
                    Mode::Level => {
                        self.runtime_mut().level.extend((*address..).zip(bytes));
                        self.refresh_overlay();
                    }
                    Mode::Bits => {
                        let level = &mut self.runtime_mut().level;
                        (*address..).zip(bytes).for_each(|(a, b)| *level.entry(a).or_insert(0) |= b);
                        self.refresh_overlay();
                    }
                }
            }
            Effect::Sequence { .. } => {
                self.runtime_mut(); // the cursor is saved with the event state
                self.start_sequence(effect, payload);
            }
            Effect::Release { address, width, mask } => {
                self.seqs.borrow_mut().release(*address, u32::from(*width));
                if let Some(rt) = self.events.as_mut() {
                    (*address..*address + u32::from(*width)).for_each(|a| {
                        let keep = mask.and_then(|m| rt.level.get(&a).map(|v| v & !m)).unwrap_or(0);
                        if keep == 0 {
                            rt.level.remove(&a);
                        } else {
                            rt.level.insert(a, keep);
                        }
                    });
                }
                self.refresh_overlay();
            }
            Effect::Key { op, value } => {
                let key = self.key.get();
                self.key.set(match op {
                    KeyOp::Set => *value,
                    KeyOp::Or => key | value,
                    KeyOp::AndNot => key & !value,
                });
            }
            Effect::Ddc(rx) => self.deliver_ddc(rx, payload)?,
            Effect::Irq { number, assert: true } => self.raise_irq(*number)?,
            Effect::Irq { number, assert: false } => self.lower_irq(*number)?,
        }
        Ok(())
    }
}
