//! Observers: watch ranges, the register access log, the bus trace and the executed-instruction set.
//!
//! All of them look at the loads and stores of the core through [`Observed`], a [`CpuMemory`] wrapper that
//! `Machine::pass_body` and the tick handler use only while an observer is installed; with none installed the run takes
//! the old path (one `bool` test per pass), so the cost is a branch. What an access record carries:
//!
//! * `pc` and `icount` are those of the start of the whole block the access is in (the Python `cpu.pc` and
//!   `cpu.icount` while a block runs, which is what `touch_census.py` and the Python bus trace record); the accesses of
//!   the tick handler carry the handler entry and the `icount` of the tick;
//! * a stop watch ends the run at the end of the block holding the access (block granular, like `Cpu.run`), or, with
//!   `Machine::set_exact_watch_stop` on, right after the accessing instruction;
//! * the register log and the bus trace see register space only (`0xA0000000` for 16 MiB); watches see any address;
//! * a store is recorded before it is attempted (a refused store is still an attempt, as in the Python tracer), a load
//!   after it (a refused load has no value and an error class).
//!
//! Hooks (the machine's stand-ins and the caller's) and the debugger-style reads of the `Machine` API are not observed.

#[cfg(test)]
use emu_aeon_exec::CpuMemory;
#[cfg(test)]
use emu_core::{Addr, EmuResult};
use emu_core::{EmuError, Width};
use std::cell::Cell;
use std::collections::BTreeMap;
use std::rc::Rc;

mod api;
#[cfg(test)]
mod guard_tests;
mod memory;
#[cfg(test)]
mod tests;
mod xc;

pub(crate) use memory::Observed;
pub use xc::{XC_UNSELECTED, XcAccess};

/// Watch on loads.
pub const WATCH_READ: u8 = 1;
/// Watch on stores.
pub const WATCH_WRITE: u8 = 2;
/// `Watch.flags` bit: accesses made by the tick handler do not match.
pub const WATCH_NO_TICK: u8 = 1;
/// What a caller gets by default for the cap of recorded watch hits.
pub const DEFAULT_HIT_CAP: usize = 100_000;

const MMIO_START: u32 = 0xA000_0000;
const MMIO_END: u32 = 0xA100_0000;

/// What a watch does when it matches.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum WatchAction {
    /// Record the hit and go on.
    Log,
    /// Record the hit and end the run at the end of the block.
    Stop,
    /// Stores only: record the hit and refuse the store (it does not happen; the run ends with an error naming the
    /// watch). This is the reservation guard of the reference emulator (`reservation.Guard`) at instruction granularity.
    Deny,
}

/// One watch: `start .. start + len` on loads, stores or both.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Watch {
    /// Id returned when it was added (never 0).
    pub id: u32,
    /// First byte.
    pub start: u32,
    /// Length in bytes (an access matches if any of its bytes is inside).
    pub len: u32,
    /// `WATCH_READ | WATCH_WRITE` bits.
    pub kinds: u8,
    /// Log, stop or deny.
    pub action: WatchAction,
    /// `WATCH_*` flag bits (`WATCH_NO_TICK`).
    pub flags: u8,
    /// Only accesses of a block that starts in `[lo, hi)` match (`None`: any pc).
    pub pcs: Option<(u32, u32)>,
}

/// One access that matched a watch.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct WatchHit {
    /// 1-based order number of the hit (counts dropped ones too).
    pub seq: u64,
    /// The watch that matched (the first one in the order added).
    pub id: u32,
    /// `icount` at the start of the block.
    pub icount: u64,
    /// pc at the start of the block.
    pub pc: u32,
    /// Byte address of the access.
    pub addr: u32,
    /// Width in bytes.
    pub size: u8,
    /// True for a store.
    pub write: bool,
    /// Value stored or loaded (`None` for a refused load).
    pub value: Option<u32>,
    /// True if this hit ended the run.
    pub stop: bool,
}

/// What the register log keeps per register address (the access address, not the byte).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct RegUse {
    /// Loads.
    pub reads: u64,
    /// Stores.
    pub writes: u64,
    /// pc of the block of the first access.
    pub first_pc: u32,
    /// `icount` of the block of the first access.
    pub first_icount: u64,
}

/// One register access of the bus trace (the record of `bus_trace_<image>_*.jsonl`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct TraceRec {
    /// 1-based order number.
    pub seq: u64,
    /// `icount` at the start of the block.
    pub icount: u64,
    /// Byte address.
    pub address: u32,
    /// Width in bytes.
    pub size: u8,
    /// True for a store.
    pub write: bool,
    /// Value (`None` for a refused load).
    pub value: Option<u32>,
    /// Boot phase name at the time.
    pub phase: &'static str,
    /// Class name of the error of a refused load.
    pub error: Option<&'static str>,
}

/// The Python exception class an error corresponds to (the `error` field of the trace).
#[must_use]
pub fn error_class(e: &EmuError) -> &'static str {
    match e {
        EmuError::BadAccess { .. } | EmuError::ReadOnlyStore(_) => "BadAccess",
        EmuError::Misaligned { .. } => "Misaligned",
        EmuError::UnknownRegister(_) => "UnknownRegister",
        EmuError::UnknownInstruction { .. } => "UnknownInstruction",
        EmuError::Stuck(_) => "Stuck",
        EmuError::CrcLoop(_) => "CrcLoop",
        EmuError::BusHang(_) => "BusHang",
        EmuError::BadRegister(_) => "BadRegister",
        EmuError::InvalidImage(_) => "InvalidImage",
        EmuError::InvalidArgument(_) => "InvalidArgument",
    }
}

/// The installed observers (private to the machine; the `Machine` methods below are the API).
#[derive(Default)]
pub(crate) struct Observers {
    pub(crate) active: bool,
    watches: Vec<Watch>,
    next_id: u32,
    hits: Vec<WatchHit>,
    hit_seq: Rc<Cell<u64>>,
    hit_cap: usize,
    pub(crate) stopped: Option<WatchHit>,
    denied: Option<WatchHit>,
    /// Instruction-level stop mode (see `Machine::set_exact_watch_stop`).
    pub(crate) exact: bool,
    in_tick: bool,
    reglog: Option<BTreeMap<u32, RegUse>>,
    xc: xc::XcLog,
    trace: Option<Vec<TraceRec>>,
    trace_cap: usize,
    trace_seq: u64,
    pc: u32,
    icount: u64,
    phase: &'static str,
    /// The flight recorder's ring of block starts, `None` unless asked for.
    pub(crate) ring: Option<crate::recorder::BlockRing>,
    /// The stack monitor, `None` unless asked for.
    pub(crate) stack: Option<Box<crate::stack::Monitor>>,
    /// The data-cache checker, `None` unless asked for.
    pub(crate) dcache: Option<Box<crate::dcache::Monitor>>,
    /// The trust recorder, `None` unless asked for.
    pub(crate) trust: Option<Box<crate::trust::Recorder>>,
    /// The patch-gate record, `None` unless asked for.
    pub(crate) effects: Option<Box<crate::effects::Effects>>,
}

impl Observers {
    fn refresh(&mut self) {
        self.active = !self.watches.is_empty()
            || self.reglog.is_some()
            || self.trace.is_some()
            || self.stack.is_some()
            || self.trust.is_some()
            || self.dcache.is_some()
            || self.effects.is_some();
    }

    pub(crate) fn begin_block(&mut self, pc: u32, icount: u64, phase: &'static str) {
        (self.pc, self.icount, self.phase) = (pc, icount, phase);
    }

    pub(crate) fn set_tick(&mut self, on: bool) {
        self.in_tick = on;
        if let Some(s) = self.stack.as_mut() {
            s.tick(on);
        }
        if let Some(t) = self.trust.as_mut() {
            t.tick(on);
        }
        if let Some(d) = self.dcache.as_mut() {
            d.tick();
        }
    }

    /// The shared hit counter (hooks read it to mark where in the hit order they ran).
    pub(crate) fn seq_cell(&self) -> Rc<Cell<u64>> {
        Rc::clone(&self.hit_seq)
    }

    pub(crate) fn hit_count(&self) -> u64 {
        self.hit_seq.get()
    }

    fn note(&mut self, write: bool, addr: u32, width: Width, result: Result<u32, &EmuError>) {
        let size = width.bytes() as u8;
        let value = result.ok();
        if (MMIO_START..MMIO_END).contains(&addr) {
            self.xc.note(self.reglog.is_some(), addr, write, value);
            if let Some(log) = self.reglog.as_mut() {
                let e = log.entry(addr).or_insert(RegUse {
                    first_pc: self.pc,
                    first_icount: self.icount,
                    ..RegUse::default()
                });
                if write {
                    e.writes += 1;
                } else {
                    e.reads += 1;
                }
            }
            if let Some(trace) = self.trace.as_mut() {
                self.trace_seq += 1;
                if trace.len() < self.trace_cap {
                    let error = result.err().map(error_class);
                    trace.push(TraceRec {
                        seq: self.trace_seq,
                        icount: self.icount,
                        address: addr,
                        size,
                        write,
                        value,
                        phase: self.phase,
                        error,
                    });
                }
            }
        }
        let last = addr.wrapping_add(u32::from(size) - 1);
        let kind = if write { WATCH_WRITE } else { WATCH_READ };
        let (pc, tick) = (self.pc, self.in_tick);
        let Some(w) = self.watches.iter().find(|w| {
            w.kinds & kind != 0
                && addr <= w.start.wrapping_add(w.len.saturating_sub(1))
                && last >= w.start
                && w.len > 0
                && !(tick && w.flags & WATCH_NO_TICK != 0)
                && w.pcs.is_none_or(|(lo, hi)| (lo..hi).contains(&pc))
        }) else {
            return;
        };
        self.hit_seq.set(self.hit_seq.get() + 1);
        let seq = self.hit_seq.get();
        let stop = w.action != WatchAction::Log;
        let hit = WatchHit { seq, id: w.id, icount: self.icount, pc, addr, size, write, value, stop };
        if w.action == WatchAction::Deny {
            self.denied.get_or_insert(hit);
        }
        if self.hits.len() < self.hit_cap {
            self.hits.push(hit);
        }
        if stop && self.stopped.is_none() {
            self.stopped = Some(hit);
        }
    }
}
