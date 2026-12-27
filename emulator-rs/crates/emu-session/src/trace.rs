//! The trace ring (phase 2): events the machine produced since the last `drain` (break points reached, watch hits, changes,
//! posted events, marks, halts). Bounded: when it is full the oldest event is dropped and the next `drain` says so
//! (`truncated`, `dropped`). `drain` returns the events and clears the ring.

use serde_json::{Map, Value, json};
use std::collections::VecDeque;

/// The ring size unless `trace` sets another.
pub const DEFAULT_CAPACITY: usize = 1024;
/// The largest ring `trace` may ask for.
pub const MAX_CAPACITY: usize = 65_536;

/// The events and the counters of what was lost.
pub struct Ring {
    cap: usize,
    seq: u64,
    dropped: u64,
    events: VecDeque<Value>,
}

impl Default for Ring {
    fn default() -> Self {
        Self { cap: DEFAULT_CAPACITY, seq: 0, dropped: 0, events: VecDeque::new() }
    }
}

impl Ring {
    /// Adds an event of `kind` with these fields (an object; `seq` and `kind` are put in front of them).
    pub fn push(&mut self, kind: &str, fields: Value) {
        self.seq += 1;
        let mut o = Map::new();
        o.insert("seq".into(), json!(self.seq));
        o.insert("kind".into(), json!(kind));
        if let Value::Object(f) = fields {
            o.extend(f);
        }
        if self.events.len() >= self.cap {
            self.events.pop_front();
            self.dropped += 1;
        }
        self.events.push_back(Value::Object(o));
    }

    /// Counts events lost before they reached the ring (watch hits past the machine's own cap).
    pub fn lose(&mut self, n: u64) {
        self.dropped += n;
    }

    /// Sets the capacity (the oldest events go if it shrinks).
    pub fn set_capacity(&mut self, cap: usize) {
        self.cap = cap;
        while self.events.len() > cap {
            self.events.pop_front();
            self.dropped += 1;
        }
    }

    /// The capacity.
    #[must_use]
    pub fn capacity(&self) -> usize {
        self.cap
    }

    /// Events waiting.
    #[must_use]
    pub fn len(&self) -> usize {
        self.events.len()
    }

    /// True if none wait.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.events.is_empty()
    }

    /// Forgets everything (a restore or a load): the sequence goes on, the lost count restarts.
    pub fn clear(&mut self) {
        self.events.clear();
        self.dropped = 0;
    }

    /// The oldest `max` events (all if `None`), removed; whether events were lost since the last drain.
    pub fn drain(&mut self, max: Option<usize>) -> Value {
        let n = max.map_or(self.events.len(), |m| m.min(self.events.len()));
        let events: Vec<Value> = self.events.drain(..n).collect();
        let dropped = std::mem::take(&mut self.dropped);
        json!({"events": events, "truncated": dropped > 0, "dropped": dropped, "remaining": self.events.len()})
    }
}
