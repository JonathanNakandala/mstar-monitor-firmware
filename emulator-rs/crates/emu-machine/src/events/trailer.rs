//! The event state of a [`Machine`] across snapshot and restore, and the state made by posting an event without a
//! schedule. Such "posted" state holds what the event left behind (level bytes, sequence, DDC FIFO, log), so it takes
//! effect and survives a restore. A machine that never needs it snapshots to the same bytes as before.

use super::runtime::{EventRuntime, Trailer};
use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};
use emu_devices::codec::{Reader, Writer};
use std::collections::BTreeMap;

/// The attached schedule with its cursors. A snapshot holds the cursors only and is decoded against the attached
/// schedule, so a caller that goes between timelines keeps this beside each snapshot.
#[derive(Clone, Debug)]
pub struct EventState(Option<EventRuntime>);

impl Machine {
    /// The attached schedule, to keep beside a [`Machine::snapshot`].
    #[must_use]
    pub fn event_state(&self) -> EventState {
        EventState(self.events.clone())
    }

    /// Puts an [`Machine::event_state`] back. Call it before [`Machine::restore`] of the snapshot taken with it.
    pub fn set_event_state(&mut self, state: &EventState) {
        self.remove_fifo_hook();
        self.events.clone_from(&state.0);
        self.install_fifo_hook();
    }

    /// The event state, started as "posted" state when nothing is attached.
    pub(super) fn runtime_mut(&mut self) -> &mut EventRuntime {
        let time = if self.events.is_none() { self.now().unwrap_or(0) } else { 0 };
        let icount = self.cpu.icount;
        self.events.get_or_insert_with(|| EventRuntime::posted(time, icount))
    }

    /// The snapshot trailer, present only while there is event state.
    pub(crate) fn events_trailer(&self, w: &mut Writer) {
        if let Some(rt) = &self.events {
            rt.encode(w, self.key.get(), &self.signal_rows, &self.seqs.borrow());
        }
    }

    /// Decodes the trailer (if any) against the attached schedule; nothing changes yet.
    pub(crate) fn events_decode(&self, r: &mut Reader<'_>) -> EmuResult<Option<Trailer>> {
        if r.done().is_ok() {
            return Ok(None);
        }
        if let Some(rt) = self.events.as_ref().filter(|rt| !rt.posted) {
            return rt.decode(r).map(Some);
        }
        let posted = EventRuntime::posted(0, 0).decode(r).ok().filter(|t| t.rt.posted);
        posted.map(Some).ok_or_else(|| {
            EmuError::InvalidImage("snapshot: made with a schedule attached, this machine has none".into())
        })
    }

    /// Puts the decoded trailer back; without one an attached schedule starts over from the restored moment, as it does
    /// (keeping the posted levels) for posted state.
    pub(crate) fn events_restore(&mut self, t: Option<Trailer>, signal: BTreeMap<u32, u8>) {
        self.remove_fifo_hook();
        let scheduled = self.events.take().filter(|rt| !rt.posted);
        if let Some(t) = t {
            self.key.set(t.key);
            self.signal_rows = t.base;
            let mut rt = t.rt;
            if rt.posted && scheduled.is_some() {
                let (level, fifo) = (std::mem::take(&mut rt.level), rt.fifo.take());
                rt = rt.restarted(self.now().unwrap_or(0), self.cpu.icount);
                (rt.level, rt.fifo, rt.posted) = (level, fifo, false);
            }
            self.events = Some(rt);
            self.seqs.borrow_mut().items = t.seqs.items;
            self.install_fifo_hook();
            if !self.seqs.borrow().is_empty() {
                self.ensure_seq_port();
            }
        } else {
            self.signal_rows = signal;
            if let Some(rt) = scheduled {
                let origin = self.now().unwrap_or(0);
                self.events = Some(rt.restarted(origin, self.cpu.icount));
            }
            self.seqs.borrow_mut().clear();
        }
        self.refresh_overlay();
    }
}
