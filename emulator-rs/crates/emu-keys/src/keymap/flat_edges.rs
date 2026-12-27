//! Flat UI-state graph: per-state outcomes of an event, the key-to-event arrays, and an offline replay of a key walk.
//!
//! A key press is `key index -> event` through the event array of the focused row of the current state, then
//! `(state, event) -> outcome` through the handler paths. Guards on the state and focus bytes are evaluated; guards on
//! settings bytes or call results stay open unless the caller supplies their value (`assume`, keyed by the guard label).

#![allow(clippy::many_single_char_names)]

use super::flat_graph::{FlatGraph, KEYS};
use super::flat_ops::Program;
use super::flat_paths::{Cfg, Effect, Guard, Label, Path, Target, Val, explore};
use super::image::AppImage;
use std::collections::BTreeMap;

/// Outcomes by `(state, row, event)`.
pub type Cells = BTreeMap<(u8, u8, u32), Vec<Outcome>>;

/// Where an event takes the UI state.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Tgt {
    /// A constant state.
    Goto(u8),
    /// The link byte of the focused row.
    Link,
    /// The event number itself (events 5 to 7 enter the state of that number).
    Event,
    /// No state change.
    Stay,
    /// A value or exit the walk could not name.
    Unknown(String),
}

/// One way a handler can end for a given state and focus.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Outcome {
    /// The state it reaches.
    pub target: Tgt,
    /// Guards on bytes other than the state and focus (settings, call results) that must hold.
    pub open: Vec<Guard>,
    /// Focus byte written after the state, when the path wrote it.
    pub focus: Option<Target>,
}

fn to_outcomes(paths: &[Path]) -> Vec<Outcome> {
    let mut out: Vec<Outcome> = Vec::new();
    for p in paths {
        let (target, focus) = match &p.effect {
            Effect::Goto { state: Target::Const(c), focus, .. } => (Tgt::Goto(*c), focus.clone()),
            Effect::Goto { state: Target::Sym(Label::Row(6)), focus, .. } => (Tgt::Link, focus.clone()),
            Effect::Goto { state: Target::Sym(Label::Event), focus, .. } => (Tgt::Event, focus.clone()),
            Effect::Goto { state: Target::Sym(l), .. } => (Tgt::Unknown(l.to_string()), None),
            Effect::NoChange => (Tgt::Stay, None),
            Effect::Via(t) => (Tgt::Unknown(format!("via {t:x}")), None),
            Effect::Cut => (Tgt::Unknown("cut".into()), None),
        };
        let o = Outcome { target, open: p.guards.clone(), focus };
        if !out.contains(&o) {
            out.push(o);
        }
    }
    out
}

/// Explores every `(state, row, event)` the readable event arrays name, with the state and focus known.
#[must_use]
pub fn build_cells(img: &AppImage<'_>, prog: &Program, cfg: &Cfg<'_>, regs: &[Val], g: &FlatGraph) -> Cells {
    let mut out = Cells::new();
    for rec in &g.table.recs {
        for (ri, row) in rec.rows.iter().enumerate() {
            for e in row.keys.iter().flatten().copied().filter(|e| *e != 0) {
                let Some(entry) = g.handlers.get(&e).map(|h| h.entry).or_else(|| img.u32(g.jt.base + 4 * e)) else {
                    continue;
                };
                let c = Cfg { known: Some((rec.state, ri as u8)), ..*cfg };
                out.entry((rec.state, ri as u8, e)).or_insert_with(|| to_outcomes(&explore(prog, &c, entry, regs)));
            }
        }
    }
    out
}

/// The outcomes of `event` in `state` with `row` focused (empty when the event is not in a readable event array there).
#[must_use]
pub fn outcomes(g: &FlatGraph, state: u8, row: usize, event: u32) -> Vec<Outcome> {
    g.cells.get(&(state, row as u8, event)).cloned().unwrap_or_default()
}

/// The event a key index produces on `row` of `state` (0 means none), when the array is readable.
#[must_use]
pub fn key_event(g: &FlatGraph, state: u8, row: usize, key: usize) -> Option<u32> {
    let r = g.table.recs.get(usize::from(state))?.rows.get(row)?;
    r.keys.as_ref().and_then(|k| k.get(key).copied())
}

/// How a replayed step came out.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Verdict {
    /// One state follows (every surviving outcome agrees).
    Predicted,
    /// Several states are possible: the open guards decide.
    Ambiguous(Vec<u8>),
    /// The key makes no event, the event does nothing, or the array is not readable offline: the state stays.
    NoEffect,
    /// A target the walk could not name; the caller must supply the state.
    Assisted(String),
}

/// One replayed step.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Step {
    /// Key index pressed.
    pub key: usize,
    /// The event it made.
    pub event: Option<u32>,
    /// State and row before.
    pub before: (u8, usize),
    /// Predicted state and row after (the row is 0 when the focus is not named).
    pub after: (u8, usize),
    /// The verdict.
    pub verdict: Verdict,
}

fn holds_with(g: &Guard, assume: &BTreeMap<String, i64>) -> Option<bool> {
    assume.get(&g.label.to_string()).map(|v| g.eval(*v))
}

fn resolve(o: &Outcome, ctx: (u8, u8, u32), assume: &BTreeMap<String, i64>) -> Option<Result<u8, String>> {
    if o.open.iter().any(|g| holds_with(g, assume) == Some(false)) {
        return None;
    }
    let (from, link, event) = ctx;
    Some(match &o.target {
        Tgt::Goto(c) => Ok(*c),
        Tgt::Link => Ok(link),
        Tgt::Event => Ok(u8::try_from(event).unwrap_or(0)),
        Tgt::Stay => Ok(from),
        Tgt::Unknown(s) => Err(s.clone()),
    })
}

fn row_after(o: &Outcome) -> usize {
    match o.focus {
        Some(Target::Const(c)) => usize::from(c),
        _ => 0,
    }
}

/// The prediction for `event` in `state` with `row` focused: the verdict and the state and row after.
#[must_use]
pub fn predict(
    g: &FlatGraph,
    state: u8,
    row: usize,
    event: u32,
    assume: &BTreeMap<String, i64>,
) -> (Verdict, (u8, usize)) {
    let link = g.table.recs.get(usize::from(state)).and_then(|r| r.rows.get(row)).map_or(6, |r| r.link);
    let outs = outcomes(g, state, row, event);
    let alive: Vec<(Result<u8, String>, &Outcome)> =
        outs.iter().filter_map(|o| resolve(o, (state, link, event), assume).map(|r| (r, o))).collect();
    let known: Vec<u8> = alive.iter().filter_map(|(r, _)| r.as_ref().ok().copied()).collect();
    let unknown = alive.iter().find_map(|(r, _)| r.as_ref().err().cloned());
    let same = (state, row);
    match (known.as_slice(), unknown) {
        ([], None) => (Verdict::NoEffect, same),
        (_, Some(u)) => (Verdict::Assisted(u), same),
        ([t, rest @ ..], None) if rest.iter().all(|x| x == t) => {
            let after = (*t, if *t == state { row } else { alive.first().map_or(0, |(_, o)| row_after(o)) });
            let stay = *t == state && alive.iter().all(|(_, o)| o.target == Tgt::Stay);
            (if stay { Verdict::NoEffect } else { Verdict::Predicted }, after)
        }
        (many, None) => {
            let mut v = many.to_vec();
            v.sort_unstable();
            v.dedup();
            (Verdict::Ambiguous(v), same)
        }
    }
}

/// Replays `keys` (key indexes) from `start`; the settings and call results come from `assume` (label text to value).
/// A step whose outcome is not a single known state is not guessed: it is `Assisted` or `Ambiguous` and the state stays.
#[must_use]
pub fn replay(g: &FlatGraph, start: (u8, usize), keys: &[usize], assume: &BTreeMap<String, i64>) -> Vec<Step> {
    let mut at = start;
    let mut out = Vec::new();
    for &key in keys {
        let before = at;
        let event = key_event(g, at.0, at.1, key).filter(|e| *e != 0);
        let (verdict, after) = event.map_or((Verdict::NoEffect, before), |e| predict(g, at.0, at.1, e, assume));
        at = after;
        out.push(Step { key, event, before, after, verdict });
    }
    out
}

/// The number of `(state, row, key)` cells whose event array is readable and not all zero.
#[must_use]
pub fn live_cells(g: &FlatGraph) -> usize {
    g.table
        .recs
        .iter()
        .flat_map(|r| r.rows.iter().filter_map(|w| w.keys))
        .map(|k| k.iter().take(KEYS).filter(|e| **e != 0).count())
        .sum()
}
