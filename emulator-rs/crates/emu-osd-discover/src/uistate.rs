//! The UI state byte: memory that changes with key presses and nothing else. The data region is read at the end of every walk
//! phase (and after every hold); a byte is a candidate when it is stable in both idle windows, changes in key phases, has few
//! distinct values and goes back to a value it had. Bytes the code names often (absolute references) rank higher: a state
//! byte is read all over the application.

use crate::walk::{At, Phase};
use emu_machine::Machine;
use std::collections::{BTreeMap, BTreeSet, HashMap};

/// The data region read by default: the application's data and bss on every image seen so far.
pub const REGION: (u32, u32) = (0x30_0000, 0x60_0000);

/// What one changing address did over the walk.
#[derive(Clone, Debug, Default)]
struct Trace {
    first: u8,
    values: Vec<u8>,
    key_phases: BTreeSet<u32>,
    idle_changes: u32,
}

/// Watches a byte range across the walk (the `emu watch` question: which bytes were written with a value change, and when).
pub struct Watch {
    lo: u32,
    prev: Option<Vec<u8>>,
    traces: BTreeMap<u32, Trace>,
}

/// A ranked candidate.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct UiCand {
    /// Address.
    pub addr: u32,
    /// Key phases in which the byte changed.
    pub phases: Vec<String>,
    /// Values seen (first is the one before any key).
    pub values: Vec<u8>,
    /// True if it went back to a value it had.
    pub reverts: bool,
    /// Code sites naming the address.
    pub xrefs: u32,
    /// Rank score.
    pub score: u32,
}

/// Reads `lo..hi` in 64 KiB pieces; unreadable pieces read as zero.
#[must_use]
pub fn read_region(m: &Machine, lo: u32, hi: u32) -> Vec<u8> {
    let mut out = Vec::with_capacity((hi - lo) as usize);
    let mut a = lo;
    while a < hi {
        let n = (hi - a).min(0x1_0000);
        out.extend(m.read_memory(a, n as usize).unwrap_or_else(|_| vec![0; n as usize]));
        a += n;
    }
    out
}

impl Watch {
    /// A watch of the region starting at `lo`.
    #[must_use]
    pub fn new(lo: u32) -> Self {
        Self { lo, prev: None, traces: BTreeMap::new() }
    }

    /// Feeds the region as read after `at` of `phase`.
    pub fn feed(&mut self, now: &[u8], phases: &[Phase], phase: u32, at: At) {
        let Some(prev) = self.prev.replace(now.to_vec()) else { return };
        let Some(ph) = phases.get(phase as usize) else { return };
        if ph.label == "settle" || at == At::Start {
            return;
        }
        let idle = !ph.key;
        for (i, (a, b)) in prev.iter().zip(now).enumerate() {
            if a == b {
                continue;
            }
            let t = self.traces.entry(self.lo + i as u32).or_insert_with(|| Trace {
                first: *a,
                values: vec![*a],
                ..Trace::default()
            });
            if t.values.len() < 64 {
                t.values.push(*b);
            }
            if idle {
                t.idle_changes += 1;
            } else {
                t.key_phases.insert(phase);
            }
        }
    }

    /// Candidates, best first: stable at idle, changing with keys, at most 24 distinct values; a state byte takes at least three values, a flag two.
    #[must_use]
    pub fn rank(&self, phases: &[Phase], refs: &HashMap<u32, u32>, top: usize) -> Vec<UiCand> {
        let mut v: Vec<UiCand> = self
            .traces
            .iter()
            .filter(|(_, t)| t.idle_changes == 0 && !t.key_phases.is_empty())
            .filter_map(|(&addr, t)| {
                let distinct: BTreeSet<u8> = t.values.iter().copied().collect();
                if distinct.len() > 24 {
                    return None;
                }
                let reverts = t.values.iter().skip(1).any(|v| *v == t.first);
                let xrefs = refs.get(&addr).copied().unwrap_or(0);
                let n = t.key_phases.len() as u32;
                let score = 10 * n.min(5)
                    + if reverts { 15 } else { 0 }
                    + xrefs.min(100) / 2
                    + if (3..=12).contains(&distinct.len()) { 20 } else { 0 };
                let phases =
                    t.key_phases.iter().filter_map(|p| phases.get(*p as usize)).map(|p| p.label.clone()).collect();
                Some(UiCand { addr, phases, values: t.values.clone(), reverts, xrefs, score })
            })
            .collect();
        v.sort_by(|a, b| b.score.cmp(&a.score).then(a.addr.cmp(&b.addr)));
        v.truncate(top);
        v
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn walk() -> Vec<Phase> {
        ["settle", "idle1", "key:menu", "key:exit"]
            .iter()
            .map(|l| Phase { label: (*l).into(), key: l.starts_with("key") })
            .collect()
    }

    #[test]
    fn a_state_byte_that_follows_keys_and_returns_outranks_a_timer() {
        let ph = walk();
        let mut w = Watch::new(0x100);
        let mut mem = vec![0u8; 16];
        mem[3] = 0x10; // state byte
        w.feed(&mem, &ph, 0, At::End);
        mem[7] = 1; // free-running counter: changes in idle too
        w.feed(&mem, &ph, 1, At::End);
        mem[7] = 2;
        mem[3] = 0x17;
        w.feed(&mem, &ph, 2, At::Held);
        mem[7] = 3;
        mem[3] = 0x10;
        w.feed(&mem, &ph, 2, At::End);
        mem[3] = 0x18;
        w.feed(&mem, &ph, 3, At::Held);
        let refs = HashMap::from([(0x103, 30)]);
        let r = w.rank(&ph, &refs, 5);
        assert_eq!(r.first().map(|c| (c.addr, c.reverts)), Some((0x103, true)));
        assert!(r.iter().all(|c| c.addr != 0x107), "the counter changed while idle");
        assert_eq!(r[0].phases, ["key:menu", "key:exit"]);
    }
}
