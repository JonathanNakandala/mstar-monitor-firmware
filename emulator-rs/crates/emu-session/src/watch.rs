//! Watch points on RAM (phase 2): reads, writes, or changes of 1 to 64 bytes. The range must be readable by `mem` (the same
//! policy: never register space, flash or a key range; unknown means protected), so a watch can never be a way to look at
//! what a read refuses. A watch logs into the trace ring; with `stop` it also ends a `run_until` at the end of the block that
//! made the access. A `change` watch (1, 2 or 4 bytes) logs only the writes that changed the value, with old and new.

use crate::policy::check_read;
use crate::proto::Failure;
use crate::trace::Ring;
use emu_machine::{Machine, WATCH_READ, WATCH_WRITE, WatchAction};
use serde_json::json;

/// Most watches a session keeps.
pub const MAX_WATCHES: usize = 16;
/// Most bytes one watch covers.
pub const MAX_WATCH_LEN: u32 = 64;
/// Hits the machine keeps between two looks (a block holds few accesses; more are counted as dropped).
const HIT_CAP: usize = 8192;

/// What a watch reports.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Kind {
    /// Loads.
    Read,
    /// Stores.
    Write,
    /// Loads and stores.
    Rw,
    /// Stores that changed the value.
    Change,
}

impl Kind {
    /// Parses the request word.
    ///
    /// # Errors
    /// Another word.
    pub fn parse(s: &str) -> Result<Self, Failure> {
        match s {
            "read" => Ok(Self::Read),
            "write" => Ok(Self::Write),
            "rw" => Ok(Self::Rw),
            "change" => Ok(Self::Change),
            o => Err(Failure::bad(format!("kind: {o:?} is not read, write, rw or change"))),
        }
    }

    fn word(self) -> &'static str {
        match self {
            Self::Read => "read",
            Self::Write => "write",
            Self::Rw => "rw",
            Self::Change => "change",
        }
    }
}

struct Watch {
    id: u32,
    kind: Kind,
    start: u32,
    len: u32,
    stop: bool,
    shadow: u32,
}

/// The watches of a session and how many machine hits were taken from the machine.
#[derive(Default)]
pub struct Watches {
    list: Vec<Watch>,
    seen: u64,
}

fn le(bytes: &[u8]) -> u32 {
    bytes.iter().rev().fold(0u32, |v, b| v << 8 | u32::from(*b))
}

impl Watches {
    /// Adds a watch; returns its id.
    ///
    /// # Errors
    /// `refused` outside RAM, `bad_request` for a bad length, an overlap with another watch or too many watches.
    pub fn set(&mut self, m: &mut Machine, (start, len): (u32, u32), kind: Kind, stop: bool) -> Result<u32, Failure> {
        if len == 0 || len > MAX_WATCH_LEN || (kind == Kind::Change && !matches!(len, 1 | 2 | 4)) {
            return Err(Failure::bad(format!("length: 1 to {MAX_WATCH_LEN} bytes (1, 2 or 4 for a change watch)")));
        }
        check_read(start, len as usize, m.xip())?;
        if self.list.len() >= MAX_WATCHES {
            return Err(Failure::bad(format!("{MAX_WATCHES} watches at most")));
        }
        let end = u64::from(start) + u64::from(len);
        if self.list.iter().any(|w| u64::from(w.start) < end && start < w.start + w.len) {
            return Err(Failure::bad("a watch may not overlap another one (the machine reports the first match only)"));
        }
        let kinds = match kind {
            Kind::Read => WATCH_READ,
            Kind::Write | Kind::Change => WATCH_WRITE,
            Kind::Rw => WATCH_READ | WATCH_WRITE,
        };
        let id = m.add_watch(start, len, kinds, WatchAction::Log).map_err(|e| Failure::bad(e.to_string()))?;
        m.set_watch_cap(HIT_CAP);
        let shadow = m.read_memory(start, len as usize).map_or(0, |b| le(&b));
        self.list.push(Watch { id, kind, start, len, stop, shadow });
        Ok(id)
    }

    /// Removes a watch; false if there is none with this id.
    pub fn clear(&mut self, m: &mut Machine, id: u32) -> bool {
        m.remove_watch(id);
        let n = self.list.len();
        self.list.retain(|w| w.id != id);
        self.list.len() != n
    }

    /// The ids, in the order added.
    #[must_use]
    pub fn ids(&self) -> Vec<u32> {
        self.list.iter().map(|w| w.id).collect()
    }

    /// The watches as JSON, in the order added.
    #[must_use]
    pub fn list(&self) -> Vec<serde_json::Value> {
        let w =
            |w: &Watch| json!({"id": w.id, "address": w.start, "length": w.len, "kind": w.kind.word(), "stop": w.stop});
        self.list.iter().map(w).collect()
    }

    /// After a restore: the values `change` watches compare with are the restored ones.
    pub fn resync(&mut self, m: &mut Machine) {
        // Hits the machine recorded on the discarded timeline are not reported.
        self.seen = m.watch_hit_count();
        m.clear_watch_hits();
        for w in &mut self.list {
            w.shadow = m.read_memory(w.start, w.len as usize).map_or(0, |b| le(&b));
        }
    }

    /// Takes the hits the machine recorded since the last call into the ring; the ids of the watches with `stop` that reported.
    pub fn collect(&mut self, m: &mut Machine, ring: &mut Ring) -> Vec<u32> {
        let total = m.watch_hit_count();
        if total <= self.seen {
            return Vec::new();
        }
        let hits = m.watch_hits().to_vec();
        m.clear_watch_hits();
        ring.lose(total - self.seen - hits.len() as u64);
        self.seen = total;
        let mut stops = Vec::new();
        for h in hits {
            let Some(w) = self.list.iter_mut().find(|w| w.id == h.id) else { continue };
            if w.kind == Kind::Change {
                let now = m.read_memory(w.start, w.len as usize).map_or(w.shadow, |b| le(&b));
                if now == w.shadow {
                    continue;
                }
                let fields = json!({"id": w.id, "address": w.start, "length": w.len, "old": w.shadow, "new": now,
                    "pc": h.pc, "icount": h.icount});
                ring.push("change", fields);
                w.shadow = now;
            } else {
                let access = if h.write { "write" } else { "read" };
                ring.push(
                    "watch",
                    json!({"id": w.id, "access": access, "address": h.addr, "size": h.size, "value": h.value,
                    "pc": h.pc, "icount": h.icount}),
                );
            }
            if w.stop && !stops.contains(&w.id) {
                stops.push(w.id);
            }
        }
        stops
    }
}
