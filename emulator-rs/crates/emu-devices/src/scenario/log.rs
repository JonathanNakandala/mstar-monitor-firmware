//! The access log: which registers were served from a proposed scenario row, and how often.

use super::plan::{Origin, STATUS, STATUS_LISTED};
use std::collections::BTreeMap;
use std::fmt::Write as _;

/// One byte served from a scenario row.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Served {
    /// Where the value came from.
    pub origin: Origin,
    /// Row status (always `proposed`).
    pub status: &'static str,
    /// Loads that got a scenario value.
    pub reads: u64,
    /// Stores the scenario saw (a latch acknowledge, a page select).
    pub writes: u64,
    /// Tick of the first access.
    pub first_tick: u32,
    /// Tick of the last access.
    pub last_tick: u32,
}

/// Byte address to what was served there.
#[derive(Clone, Debug, Default)]
pub struct AccessLog {
    entries: BTreeMap<u32, Served>,
}

impl AccessLog {
    fn entry(&mut self, addr: u32, origin: &Origin, tick: u32, status: &'static str) -> &mut Served {
        let e = self.entries.entry(addr).or_insert_with(|| Served {
            origin: origin.clone(),
            status,
            reads: 0,
            writes: 0,
            first_tick: tick,
            last_tick: tick,
        });
        e.origin = origin.clone();
        e.last_tick = tick;
        e
    }

    /// Notes a load served from a row.
    pub fn read(&mut self, addr: u32, origin: &Origin, tick: u32) {
        self.entry(addr, origin, tick, STATUS).reads += 1;
    }

    /// Notes a load of a spec-listed byte no row gives a value (the latch answered).
    pub fn read_listed(&mut self, addr: u32, origin: &Origin, tick: u32) {
        self.entry(addr, origin, tick, STATUS_LISTED).reads += 1;
    }

    /// Notes a store seen by a row.
    pub fn write(&mut self, addr: u32, origin: &Origin, tick: u32) {
        self.entry(addr, origin, tick, STATUS).writes += 1;
    }

    /// Served bytes in address order.
    #[must_use]
    pub fn entries(&self) -> &BTreeMap<u32, Served> {
        &self.entries
    }

    /// Forgets the log.
    pub fn clear(&mut self) {
        self.entries.clear();
    }

    /// One text line per byte: `0xADDR register (row) [tag] status reads=N writes=N`.
    #[must_use]
    pub fn report(&self) -> String {
        let mut out = String::new();
        for (a, s) in &self.entries {
            let _ = writeln!(
                out,
                "{a:#010x} {} ({}) [{:?}] {} reads={} writes={}",
                s.origin.register, s.origin.row, s.origin.tag, s.status, s.reads, s.writes
            );
        }
        out
    }
}
