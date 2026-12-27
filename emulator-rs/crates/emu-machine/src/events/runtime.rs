//! The run-time state of an attached schedule: cursors per clock, the level bytes, the log of what fired. It is part of a
//! snapshot only while a schedule is attached (a trailer after the EEPROM), so a machine without events snapshots to the
//! same bytes as before. The schedule itself is build configuration, like the hooks: restore on a machine that has the
//! same schedule attached.

use super::schedule::{Clock, Entry, Schedule};
use super::sequence::{SEQ, SeqState};
use emu_core::{EmuError, EmuResult};
use emu_devices::codec::{Reader, Writer};
use std::collections::BTreeMap;

const TRAILER: u32 = 0x3154_5645; // the bytes EVT1
/// Marks the optional section after the log: the DDC receive FIFO (present only after a `ddc` event).
const FIFO: u32 = 0x4F46_4946; // "FIFO"
/// Marks a trailer made without a schedule (restores on a machine that has none).
const POSTED: u32 = 0x5453_4F50; // "POST"

/// One event that was applied.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Fired {
    /// Event name.
    pub event: String,
    /// The counter it waited on.
    pub clock: Clock,
    /// The scheduled count.
    pub at: u64,
    /// `icount` when it was applied (a block boundary, or the tick boundary).
    pub icount: u64,
}

/// Cursors, levels and the log (see the module docs).
#[derive(Clone, Debug)]
pub(crate) struct EventRuntime {
    ticks: Vec<Entry>,
    insns: Vec<Entry>,
    pub(crate) next_tick: usize,
    pub(crate) next_insn: usize,
    pub(crate) origin_time: u32,
    pub(crate) origin_icount: u64,
    pub(crate) level: BTreeMap<u32, u8>,
    pub(crate) fired: Vec<Fired>,
    /// After a `ddc` event: the address of the firmware's bridge read routine and the receive FIFO bytes (XDATA address
    /// to byte) it answers from, as the standby CPU's XDATA keeps a message until the next one arrives.
    pub(crate) fifo: Option<(u32, BTreeMap<u32, u8>)>,
    /// No schedule was attached: a posted event made this state (see `trailer`).
    pub(crate) posted: bool,
}

/// A decoded trailer, checked before anything is changed.
pub(crate) struct Trailer {
    pub(crate) key: u32,
    pub(crate) base: BTreeMap<u32, u8>,
    pub(crate) rt: EventRuntime,
    pub(crate) seqs: SeqState,
}

impl EventRuntime {
    pub(crate) fn new(s: &Schedule, origin_time: u32, origin_icount: u64) -> Self {
        let by = |c| s.entries.iter().filter(|e| e.clock == c).cloned().collect();
        Self {
            ticks: by(Clock::Ticks),
            insns: by(Clock::Insns),
            next_tick: 0,
            next_insn: 0,
            origin_time,
            origin_icount,
            level: BTreeMap::new(),
            fired: Vec::new(),
            fifo: None,
            posted: false,
        }
    }

    /// The schedule this state runs.
    pub(crate) fn schedule(&self) -> Schedule {
        Schedule::new(self.ticks.iter().chain(&self.insns).cloned().collect())
    }

    /// The state of events posted on a machine without a schedule.
    pub(crate) fn posted(origin_time: u32, origin_icount: u64) -> Self {
        Self { posted: true, ..Self::new(&Schedule::default(), origin_time, origin_icount) }
    }

    /// The same schedule from the start, with new origins (after a restore of a snapshot taken without events).
    pub(crate) fn restarted(mut self, origin_time: u32, origin_icount: u64) -> Self {
        (self.next_tick, self.next_insn, self.origin_time, self.origin_icount) = (0, 0, origin_time, origin_icount);
        (self.level, self.fired, self.fifo) = (BTreeMap::new(), Vec::new(), None);
        self
    }

    /// The entries of `clock` whose time is up at `now` (count since the origin), advancing the cursor.
    pub(crate) fn due(&mut self, clock: Clock, now: u64) -> Vec<Entry> {
        let (list, next) = match clock {
            Clock::Ticks => (&self.ticks, &mut self.next_tick),
            Clock::Insns => (&self.insns, &mut self.next_insn),
        };
        let mut out = Vec::new();
        while let Some(e) = list.get(*next).filter(|e| e.at <= now) {
            out.push(e.clone());
            *next += 1;
        }
        out
    }

    /// The next instruction time still waiting (for tools that want to stop there).
    pub(crate) fn pending(&self) -> usize {
        self.ticks.len() - self.next_tick + self.insns.len() - self.next_insn
    }

    pub(crate) fn encode(&self, w: &mut Writer, key: u32, base: &BTreeMap<u32, u8>, seqs: &SeqState) {
        w.u32(TRAILER).u32(key).u32(self.origin_time).u64(self.origin_icount);
        w.u32(self.next_tick as u32).u32(self.next_insn as u32);
        for map in [base, &self.level] {
            w.u32(map.len() as u32);
            for (a, b) in map {
                w.u32(*a).u8(*b);
            }
        }
        w.u32(self.fired.len() as u32);
        for f in &self.fired {
            w.bytes(f.event.as_bytes()).bool(f.clock == Clock::Insns).u64(f.at).u64(f.icount);
        }
        if self.posted {
            w.u32(POSTED);
        }
        if let Some((at, bytes)) = &self.fifo {
            w.u32(FIFO).u32(*at).u32(bytes.len() as u32);
            for (a, b) in bytes {
                w.u32(*a).u8(*b);
            }
        }
        if !seqs.is_empty() {
            w.u32(SEQ);
            seqs.encode(w);
        }
    }

    /// Reads a trailer (the marker comes first) and checks the cursors against this runtime's schedule.
    pub(crate) fn decode(&self, r: &mut Reader<'_>) -> EmuResult<Trailer> {
        let bad = |what: &str| EmuError::InvalidImage(format!("snapshot: events {what}"));
        if r.u32()? != TRAILER {
            return Err(bad("trailer marker"));
        }
        let (key, origin_time, origin_icount) = (r.u32()?, r.u32()?, r.u64()?);
        let (next_tick, next_insn) = (r.u32()? as usize, r.u32()? as usize);
        if next_tick > self.ticks.len() || next_insn > self.insns.len() {
            return Err(bad("cursor is past the attached schedule (a different schedule is attached)"));
        }
        let mut maps = [BTreeMap::new(), BTreeMap::new()];
        for map in &mut maps {
            for _ in 0..r.u32()? {
                map.insert(r.u32()?, r.u8()?);
            }
        }
        let mut fired = Vec::new();
        for _ in 0..r.u32()? {
            let event = String::from_utf8(r.bytes()?.to_vec()).map_err(|_| bad("text"))?;
            let clock = if r.bool()? { Clock::Insns } else { Clock::Ticks };
            fired.push(Fired { event, clock, at: r.u64()?, icount: r.u64()? });
        }
        let [base, level] = maps;
        let (mut posted, mut fifo, mut seqs) = (false, None, SeqState::default());
        while r.done().is_err() {
            match r.u32()? {
                POSTED if !posted => posted = true,
                FIFO if fifo.is_none() => {
                    let at = r.u32()?;
                    let mut bytes = BTreeMap::new();
                    for _ in 0..r.u32()? {
                        bytes.insert(r.u32()?, r.u8()?);
                    }
                    fifo = Some((at, bytes));
                }
                SEQ if seqs.is_empty() => seqs = SeqState::decode(r)?,
                _ => return Err(bad("section marker")),
            }
        }
        let mut rt = self.clone();
        (rt.posted, rt.fifo) = (posted, fifo);
        (rt.next_tick, rt.next_insn, rt.origin_time, rt.origin_icount) =
            (next_tick, next_insn, origin_time, origin_icount);
        (rt.level, rt.fired) = (level, fired);
        Ok(Trailer { key, base, rt, seqs })
    }
}
