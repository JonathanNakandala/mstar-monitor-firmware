//! The module reservation guard: the Rust port of the Python `reservation.Guard`.
//!
//! The loader takes 64 KB of RAM from the heap for modules: `[STATE, NEW_BREAK)`. The application's heap starts at its
//! end, so a module that stores past it damages the application's data without any fault on the chip. The guard refuses
//! such a store before it happens: it is a set of deny watches over the complement of what is allowed.
//!
//! What it judges: stores made while a module call runs, by instructions that start in the reservation (the pc filter of
//! the watch is the start of the block, as the Python `cpu.pc` was). With `strict`, every store made during the call, so
//! that a stock copy routine given a wrong length is caught too; the callee targets then need to be in `allowed`.
//! Allowed without asking: the reservation, the caller's stack below its pointer at arming, and register space. A store
//! made by DMA is not seen, and the last byte of the 32-bit space (`0xFFFF_FFFF`) is not watched. Both views of RAM
//! (cached and the uncached alias at `+0x8000_0000`) are judged alike.

use crate::machine::Machine;
use crate::observe::{WATCH_WRITE, WatchAction};
use crate::session::MODULE_LOAD;
use emu_core::{EmuError, EmuResult};
use std::ops::Range;

/// First byte of the reservation (the first free heap byte of the stock firmware).
pub const STATE: u32 = 0x0053_24F0;
/// End of the reservation (exclusive).
pub const NEW_BREAK: u32 = 0x0054_24F0;
/// The module body loads here (above the stub's state words); the entry the stock code calls.
pub const LOAD: u32 = MODULE_LOAD;
/// How far below its pointer the caller's stack is allowed.
pub const STACK_ROOM: u32 = 0x1000;

const UNCACHED: u32 = 0x8000_0000;
const MMIO: Range<u32> = 0xA000_0000..0xA100_0000;

/// A store the guard refused (or a payload that does not fit).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Overrun {
    /// Address of the store (as the program wrote it, alias included).
    pub address: u32,
    /// Bytes stored.
    pub size: u32,
    /// pc of the block (0 for a payload header).
    pub pc: u32,
}

/// How a guarded call ended.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    /// Stopped at this pc (the normal return is [`Machine::CALL_RETURN`]).
    Stopped(u32),
    /// A store outside the allowed ranges was refused; it did not happen.
    Overrun(Overrun),
}

/// A payload's header, before anything is copied.
///
/// # Errors
/// The overrun when `load` is not in `[LOAD, NEW_BREAK)`, `length` is 0, or the payload ends past the reservation.
pub fn check_fits(load: u32, length: u32) -> Result<(), Overrun> {
    let fits =
        (LOAD..NEW_BREAK).contains(&load) && length >= 1 && u64::from(load) + u64::from(length) <= u64::from(NEW_BREAK);
    if fits { Ok(()) } else { Err(Overrun { address: load, size: length, pc: 0 }) }
}

/// The ranges of `[0, 2^32)` that no range of `allowed` covers (sorted, merged).
#[must_use]
pub fn complement(allowed: &[Range<u32>]) -> Vec<Range<u64>> {
    let mut spans: Vec<(u64, u64)> = allowed.iter().map(|r| (u64::from(r.start), u64::from(r.end))).collect();
    spans.sort_unstable();
    let (mut out, mut at) = (Vec::new(), 0u64);
    for (start, end) in spans {
        if end <= start {
            continue;
        }
        if start > at {
            out.push(at..start);
        }
        at = at.max(end);
    }
    if at < 1 << 32 {
        out.push(at..1 << 32);
    }
    out
}

/// Deny watches on every store outside the allowed ranges, until [`Guard::disarm`].
#[derive(Debug)]
pub struct Guard {
    ids: Vec<u32>,
}

impl Guard {
    /// Arms the guard: the allowed ranges are the reservation, `[r1 - STACK_ROOM, r1)` and `extra` (physical ranges, the
    /// uncached alias is added), plus register space. Clears the watch hits. `strict` drops the pc filter.
    ///
    /// # Errors
    /// Those of [`Machine::add_watch_ex`].
    pub fn arm(m: &mut Machine, strict: bool, extra: &[Range<u32>]) -> EmuResult<Self> {
        let sp = m.cpu.r[1];
        let mut allowed = vec![STATE..NEW_BREAK, sp.saturating_sub(STACK_ROOM)..sp];
        allowed.extend_from_slice(extra);
        let alias: Vec<Range<u32>> =
            allowed.iter().filter(|r| r.end <= UNCACHED).map(|r| r.start | UNCACHED..r.end | UNCACHED).collect();
        allowed.extend(alias);
        allowed.push(MMIO);
        m.clear_watch_hits();
        let mut guard = Self { ids: Vec::new() };
        let pcs = (!strict).then_some((STATE, NEW_BREAK));
        for span in complement(&allowed) {
            let len = u32::try_from((span.end - span.start).min(u64::from(u32::MAX))).unwrap_or(u32::MAX);
            let start = u32::try_from(span.start).map_err(|_| EmuError::InvalidArgument("range".into()))?;
            match m.add_watch_ex(start, len, WATCH_WRITE, WatchAction::Deny, 0, pcs) {
                Ok(id) => guard.ids.push(id),
                Err(e) => {
                    guard.disarm(m);
                    return Err(e);
                }
            }
        }
        Ok(guard)
    }

    /// The store the guard refused in the last run, if any.
    #[must_use]
    pub fn overrun(&self, m: &Machine) -> Option<Overrun> {
        let hit = m.watch_stop().filter(|h| self.ids.contains(&h.id))?;
        Some(Overrun { address: hit.addr, size: u32::from(hit.size), pc: hit.pc })
    }

    /// Removes the watches; returns the refused store, if the last run had one.
    pub fn disarm(self, m: &mut Machine) -> Option<Overrun> {
        let found = self.overrun(m);
        for id in &self.ids {
            m.remove_watch(*id);
        }
        found
    }

    /// Calls the module entry [`LOAD`] with `args` under the guard (armed here, disarmed on return). A refused store is
    /// [`Outcome::Overrun`]; any other error of the run is returned as it is.
    ///
    /// # Errors
    /// As [`Machine::call`], except a store the guard refused.
    pub fn call_module(
        m: &mut Machine,
        strict: bool,
        extra: &[Range<u32>],
        args: &[u32],
        limit: u64,
    ) -> EmuResult<Outcome> {
        let guard = Self::arm(m, strict, extra)?;
        let result = m.call(LOAD, args, &[], limit);
        match (guard.disarm(m), result) {
            (Some(o), _) => Ok(Outcome::Overrun(o)),
            (None, Ok(pc)) => Ok(Outcome::Stopped(pc)),
            (None, Err(e)) => Err(e),
        }
    }
}
