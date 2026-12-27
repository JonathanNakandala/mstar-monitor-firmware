//! Hook candidates from the run's control-flow statistics. Candidates only: nothing here is written into a profile, and
//! each carries the evidence (loop, counts, register sequence) a confirmation starts from.

use crate::flow::Flow;

/// One candidate for a profile hook.
#[derive(Clone, Debug)]
pub struct Candidate {
    /// The profile key: `main_loop`, `standby`, `pm_read`, or `pm_read_arg` (information, not a profile key).
    pub hook: &'static str,
    /// The address.
    pub address: u32,
    /// `I` (pattern matched with counts) or `U`.
    pub grade: char,
    /// Evidence in words.
    pub evidence: String,
    /// For `main_loop`: the loop it was found by.
    pub seen: Option<LoopSeen>,
}

/// When and how often a loop ran.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct LoopSeen {
    /// Its first instruction.
    pub head: u32,
    /// Times it went round.
    pub rounds: u64,
    /// Instruction count of the first and of the last round.
    pub first: u64,
    /// See `first`.
    pub last: u64,
}

impl LoopSeen {
    /// Whether the loop was still going round after `insns` instructions: the last round is no longer ago than four
    /// average rounds take.
    #[must_use]
    pub fn still_running(&self, insns: u64) -> bool {
        self.rounds >= MIN_ITERATIONS
            && insns.saturating_sub(self.last) <= 4 * (self.last.saturating_sub(self.first) / (self.rounds - 1)).max(1)
    }
}

/// A loop is hot enough to count.
const MIN_ITERATIONS: u64 = 3;
/// A loop in the main group ran at least this often.
const MAIN_MIN: u64 = 20;
/// The loop must have run in this share (per mille) of the end of the run.
const RECENT_PER_MILLE: u64 = 300;
/// Most routines named per loop.
const PER_LOOP: usize = 5;
/// Most main-loop candidates reported.
const MAIN_CAP: usize = 40;

/// All candidates, best first within a hook.
#[must_use]
pub fn candidates(flow: &Flow) -> Vec<Candidate> {
    let mut out = main_loop(flow);
    if out.is_empty() {
        if let Some((at, found)) = &flow.best_main {
            // The pass loop ran earlier and the application has left it since: the best set over the whole run.
            out = found
                .iter()
                .map(|c| Candidate {
                    evidence: format!(
                        "{} [found at instruction {at} of {}; the loop was not running in the last {} per mille of the run]",
                        c.evidence, flow.insns, RECENT_PER_MILLE
                    ),
                    ..c.clone()
                })
                .collect();
        }
    }
    out.extend(standby(flow));
    out.extend(pm_read(flow));
    out
}

/// The application's pass loop runs the same number of times as every loop of one pass; the iteration count of the
/// most-iterated loop with three or more per-iteration callees (spans of 0x20 bytes or more, at least `MAIN_MIN` iterations,
/// running at the end of the run) names the group.
/// Candidates: the head of each loop of the group (a self tail-call or back jump to a routine entry) and each routine called
/// once per iteration from inside one, nearest to the loop head first.
pub(crate) fn main_loop(flow: &Flow) -> Vec<Candidate> {
    let recent = flow.insns.saturating_sub(flow.insns * RECENT_PER_MILLE / 1000).max(1);
    let mut loops: Vec<(u32, u32, u64)> = flow
        .edges
        .iter()
        .filter(|(_, e)| e.count >= MIN_ITERATIONS && e.last >= recent)
        .map(|((from, to), e)| (*from, *to, e.count))
        .filter(|(from, to, _)| from - to >= 8)
        .collect();
    // Once the main program runs, a loop that already ran before it belongs to the start-up code.
    let seen = |from: u32, to: u32| flow.edges.get(&(from, to)).copied().unwrap_or_default();
    if let Some(at) = flow.main_from {
        let own: Vec<_> = loops.iter().copied().filter(|(f, t, _)| seen(*f, *t).first >= at).collect();
        if !own.is_empty() {
            loops = own;
        }
    }
    let per_loop = |(f, t, c): &(u32, u32, u64)| {
        flow.calls
            .values()
            .flat_map(|s| s.sites.iter())
            .filter(|(site, k)| (*t..=*f).contains(site) && k.abs_diff(*c) <= 1)
            .count()
    };
    // The pass loop is the most-iterated loop that calls three or more routines per iteration (a poll or copy loop calls none).
    let Some(n) = loops.iter().filter(|l| l.2 >= MAIN_MIN && l.0 - l.1 >= 0x20 && per_loop(l) >= 3).map(|l| l.2).max()
    else {
        return Vec::new();
    };
    let mut in_group: Vec<_> = loops.into_iter().filter(|(_, _, c)| c.abs_diff(n) <= 1).collect();
    in_group.sort_by_key(|l| (std::cmp::Reverse(per_loop(l)), l.0 - l.1));
    let mut out: Vec<Candidate> = Vec::new();
    let mut add = |c: Candidate| {
        if !out.iter().any(|o| o.address == c.address && o.hook == c.hook) && out.len() < MAIN_CAP {
            out.push(c);
        }
    };
    for (from, to, c) in &in_group {
        let mut callees: Vec<(u32, u32, u64)> = flow
            .calls
            .iter()
            .flat_map(|(callee, s)| {
                s.sites
                    .iter()
                    .filter(|(site, k)| (*to..=*from).contains(site) && k.abs_diff(*c) <= 1)
                    .map(|(site, k)| (*callee, *site, *k))
            })
            .collect();
        callees.sort_by_key(|(_, site, _)| *site);
        let e = seen(*from, *to);
        let ran = Some(LoopSeen { head: *to, rounds: e.count, first: e.first, last: e.last });
        add(Candidate {
            hook: "main_loop",
            address: *to,
            grade: 'U',
            evidence: format!(
                "head of the loop {to:#x}..{from:#x} ({:#x} bytes), reached by the jump at {from:#x} {c} times: the iteration count {n} of the per-pass loops; a routine entry here is a self tail-called pass",
                from - to
            ),
            seen: ran,
        });
        for (callee, site, k) in callees.into_iter().take(PER_LOOP) {
            add(Candidate {
                hook: "main_loop",
                address: callee,
                grade: 'I',
                evidence: format!(
                    "called from {site:#x} {k} times, once per iteration of the loop {to:#x}..{from:#x} ({:#x} bytes, {c} iterations; the most-iterated loop that calls 3 or more routines per iteration, so a per-pass loop)",
                    from - to
                ),
                seen: ran,
            });
        }
    }
    out
}

fn standby(flow: &Flow) -> Vec<Candidate> {
    flow.open_frames()
        .into_iter()
        .rev()
        .take(4)
        .filter_map(|f| {
            let s = flow.calls.get(&f)?;
            (s.returned == 0).then(|| Candidate {
                hook: "standby",
                address: f,
                grade: 'U',
                evidence: format!(
                    "entered {} time(s) from {:#x} and had not returned when the run ended: a routine that never returns; whether a request flag selects it is not derived",
                    s.count,
                    s.sites.keys().next().copied().unwrap_or(0)
                ),
                seen: None,
            })
        })
        .collect()
}

/// The bridge read: per call (callees included) two or more writes to different registers, reads after the last of them, the
/// last access a data read; the same register sequence in every completed call kept (at least two).
fn pm_read(flow: &Flow) -> Vec<Candidate> {
    let mut out = Vec::new();
    for (callee, s) in &flow.calls {
        let shaped: Vec<&Vec<(u32, bool)>> = s.seqs.iter().filter(|q| bridge_shape(q)).collect();
        if shaped.len() < 2 || shaped.len() != s.seqs.len() || shaped.windows(2).any(|w| w[0] != w[1]) {
            continue;
        }
        let q = shaped[0];
        let writes: Vec<String> = q.iter().filter(|a| a.1).map(|a| format!("{:#x}", a.0)).collect();
        let last = q.last().map_or(0, |a| a.0);
        out.push(Candidate {
            hook: "pm_read",
            address: *callee,
            grade: 'I',
            evidence: format!(
                "{} calls in the run, the {} kept with the identical register sequence: writes to {} with reads after them (a register polled), final data read of {last:#x}",
                s.count,
                s.seqs.len(),
                writes.join(", ")
            ),
            seen: None,
        });
        if let Some((arg, n)) = s.r3.iter().max_by_key(|(_, n)| **n).filter(|_| s.r3.len() <= 2) {
            out.push(Candidate {
                hook: "pm_read_arg",
                address: *arg,
                grade: 'U',
                evidence: format!("r3 at entry of the pm_read candidate {callee:#x} was {arg:#x} in {n} of {} calls: the address argument of the bridge read, not a key byte (the profile's pm_key_xdata is not derived by discover)", s.count),
                seen: None,
            });
        }
    }
    out.sort_by_key(|c| {
        (
            c.hook,
            std::cmp::Reverse(
                c.evidence
                    .split_whitespace()
                    .next()
                    .and_then(|n| n.parse::<u64>().ok())
                    .filter(|_| c.hook == "pm_read"),
            ),
            c.address,
        )
    });
    // The cap is per hook: the argument rows must not push bridge-read candidates out (D7).
    let mut per_hook: std::collections::BTreeMap<&str, usize> = std::collections::BTreeMap::new();
    out.retain(|c| {
        let n = per_hook.entry(c.hook).or_insert(0);
        *n += 1;
        *n <= 12
    });
    out
}

fn bridge_shape(q: &[(u32, bool)]) -> bool {
    let first_write = q.iter().position(|a| a.1);
    let last_write = q.iter().rposition(|a| a.1);
    let (Some(fw), Some(lw)) = (first_write, last_write) else { return false };
    let writes: std::collections::BTreeSet<u32> = q.iter().filter(|a| a.1).map(|a| a.0).collect();
    let polled = q.iter().filter(|a| !a.1).any(|a| q.iter().filter(|b| !b.1 && b.0 == a.0).count() >= 2);
    polled && fw < lw && lw + 1 < q.len() && writes.len() >= 2 && q.last().is_some_and(|a| !a.1)
}
