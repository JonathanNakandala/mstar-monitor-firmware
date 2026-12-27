//! Flat-graph walk check: settings assumptions read from application memory, and a step-by-step comparison of the
//! offline prediction with an observed key walk. Each step starts from the observed state and focus (so one wrong edge does
//! not hide the next), and the verdicts are counted.

#![allow(clippy::many_single_char_names)]

use super::flat_edges::{Verdict, predict, replay};
use super::flat_graph::FlatGraph;
use super::flat_paths::{Guard, Label};
use std::collections::BTreeMap;

/// One observed step: the key index pressed and the `(state, focus)` seen after it settled.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Seen {
    /// Key index pressed.
    pub key: usize,
    /// UI state byte after the step.
    pub state: u8,
    /// Focus byte after the step.
    pub focus: u8,
}

/// Result classes of one checked step.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Score {
    /// One state predicted and it equals the observed one.
    pub exact: usize,
    /// One state predicted and the observed one differs.
    pub wrong: usize,
    /// Several candidates and the observed state is among them (or the state stays and no candidate is a change).
    pub ambiguous_hit: usize,
    /// Several candidates and the observed state is not among them.
    pub ambiguous_miss: usize,
    /// No event or no effect predicted and the state indeed stayed.
    pub no_effect_ok: usize,
    /// No event or no effect predicted but the state changed.
    pub no_effect_wrong: usize,
    /// The graph names no state for the step (assisted: the observed state is taken).
    pub assisted: usize,
}

impl Score {
    /// All steps checked.
    #[must_use]
    pub fn total(&self) -> usize {
        self.exact
            + self.wrong
            + self.ambiguous_hit
            + self.ambiguous_miss
            + self.no_effect_ok
            + self.no_effect_wrong
            + self.assisted
    }
}

fn labels(g: &FlatGraph) -> Vec<Label> {
    let mut v: Vec<Label> =
        g.cells.values().flatten().flat_map(|o| o.open.iter().map(|x: &Guard| x.label.clone())).collect();
    v.sort();
    v.dedup();
    v
}

fn value(l: &Label, read: &dyn Fn(u32, usize) -> Option<u32>) -> Option<i64> {
    match l {
        Label::Field { ptr, off } => {
            let p = read(*ptr, 4)?;
            read(p.checked_add(u32::try_from(*off).ok()?)?, 1).map(i64::from)
        }
        Label::Mem(a) => read(*a, 1).map(i64::from),
        Label::And(inner, m) => value(inner, read).map(|v| v & m),
        _ => None,
    }
}

/// The values of every settings guard label of the graph, read through `read(address, width)` (the booted application
/// memory). Labels the memory cannot answer (call results, unnamed expressions) are left out and stay open.
#[must_use]
pub fn assumptions(g: &FlatGraph, read: &dyn Fn(u32, usize) -> Option<u32>) -> BTreeMap<String, i64> {
    labels(g).iter().filter_map(|l| value(l, read).map(|v| (l.to_string(), v))).collect()
}

/// Classifies one observed outcome of an event against the prediction (`at` is the state and focus before it).
pub fn judge(
    g: &FlatGraph,
    at: (u8, u8),
    event: u32,
    seen: (u8, u8),
    assume: &BTreeMap<String, i64>,
    sc: &mut Score,
) -> Option<String> {
    let (verdict, after) = predict(g, at.0, usize::from(at.1), event, assume);
    classify(&verdict, after.0, at.0, seen.0, event, sc)
        .map(|w| format!("state {:#x} row {} event {event}: {w}, observed {:#x}", at.0, at.1, seen.0))
}

fn classify(v: &Verdict, predicted: u8, before: u8, seen: u8, event: u32, sc: &mut Score) -> Option<String> {
    let stayed = seen == before;
    match v {
        Verdict::Predicted if predicted == seen => sc.exact += 1,
        Verdict::Predicted => {
            sc.wrong += 1;
            return Some(format!("predicted {predicted:#x}"));
        }
        Verdict::Ambiguous(c) if c.contains(&seen) || (stayed && c.is_empty()) => {
            sc.ambiguous_hit += 1;
            return Some(format!("ambiguous {c:x?} (hit)"));
        }
        Verdict::Ambiguous(c) => {
            sc.ambiguous_miss += 1;
            return Some(format!("ambiguous {c:x?} (miss)"));
        }
        Verdict::NoEffect if stayed => sc.no_effect_ok += 1,
        Verdict::NoEffect => {
            sc.no_effect_wrong += 1;
            return Some(format!("no effect, event {event}"));
        }
        Verdict::Assisted(why) => {
            sc.assisted += 1;
            return Some(format!("assisted ({why})"));
        }
    }
    None
}

/// Checks `walk` against the offline prediction, step by step, from the observed state and focus. `start` is the
/// `(state, focus)` before the first key. Returns the score and one line per mismatching or ambiguous step.
#[must_use]
pub fn check(g: &FlatGraph, start: (u8, u8), walk: &[Seen], assume: &BTreeMap<String, i64>) -> (Score, Vec<String>) {
    let (mut sc, mut notes) = (Score::default(), Vec::new());
    let mut at = start;
    for s in walk {
        let step = replay(g, (at.0, usize::from(at.1)), &[s.key], assume).remove(0);
        let ev = step.event.unwrap_or(0);
        if let Some(n) = classify(&step.verdict, step.after.0, at.0, s.state, ev, &mut sc) {
            notes.push(format!("state {:#x} row {} key {}: {n}, observed {:#x}", at.0, at.1, s.key, s.state));
        }
        at = (s.state, s.focus);
    }
    (sc, notes)
}
