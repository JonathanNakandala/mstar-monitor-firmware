//! Machine-readable edge table of the flat UI-state graph: addresses, counts, our own derived edges and grades only
//! (no vendor text). One edge per `(state, row, key index)` whose event array is readable and whose entry is not zero.

#![allow(clippy::many_single_char_names)]

use super::flat_edges::{Verdict, key_event, predict};
use super::flat_graph::{FlatGraph, KEYS};
use super::flat_paths::Effect;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write;

/// What the caller knows besides the static graph.
#[derive(Clone, Debug, Default)]
pub struct Evidence {
    /// Board id for the header.
    pub board: String,
    /// Run results of `(state, row, event)`: the `(state, focus)` the dispatcher left, from poking the two bytes and calling
    /// the dispatcher with the event (grade C).
    pub observed: BTreeMap<(u8, u8, u32), (u8, u8)>,
    /// `(state, row, key)` edges also confirmed by real key presses on the machine.
    pub pressed: BTreeSet<(u8, u8, u8)>,
    /// Edges a real key press showed to end elsewhere than the dispatcher run did (the key scan handles the key itself):
    /// `(state, row, key)` to the state the press reached.
    pub overrides: BTreeMap<(u8, u8, u8), u8>,
    /// Settings and flag values read from the booted memory (guard label to value).
    pub assume: BTreeMap<String, i64>,
    /// State-byte store sites outside every event handler: `(site, constant stored if known)`.
    pub autonomous: Vec<(u32, Option<i64>)>,
}

fn class(v: &Verdict, predicted: u8, seen: Option<u8>, before: u8) -> &'static str {
    match (v, seen) {
        (Verdict::Predicted, Some(s)) => {
            if predicted == s {
                "exact"
            } else {
                "wrong"
            }
        }
        (Verdict::Predicted, None) => "predicted",
        (Verdict::Ambiguous(c), Some(s)) => {
            if c.contains(&s) {
                "candidates-hit"
            } else {
                "candidates-miss"
            }
        }
        (Verdict::Ambiguous(_), None) => "candidates",
        (Verdict::NoEffect, Some(s)) => {
            if s == before {
                "no-change"
            } else {
                "no-change-wrong"
            }
        }
        (Verdict::NoEffect, None) => "no-change",
        (Verdict::Assisted(_), _) => "assisted",
    }
}

/// Sites of the state-byte stores the handlers reach (so the caller can list the others as autonomous).
#[must_use]
pub fn handler_sites(g: &FlatGraph) -> BTreeSet<u32> {
    g.handlers
        .values()
        .flat_map(|h| h.paths.iter())
        .filter_map(|p| if let Effect::Goto { site, .. } = p.effect { Some(site) } else { None })
        .collect()
}

fn edges_json(g: &FlatGraph, ev: &Evidence) -> Vec<String> {
    let mut edges = Vec::new();
    for r in &g.table.recs {
        for ri in 0..r.rows.len() {
            for k in 0..KEYS {
                let Some(e) = key_event(g, r.state, ri, k).filter(|e| *e != 0) else { continue };
                let seen = ev.observed.get(&(r.state, ri as u8, e)).copied();
                let (v, after) = predict(g, r.state, ri, e, &ev.assume);
                let cls = class(&v, after.0, seen.map(|s| s.0), r.state);
                let over = ev.overrides.get(&(r.state, ri as u8, k as u8));
                let pressed = over.is_some() || ev.pressed.contains(&(r.state, ri as u8, k as u8));
                let (to, fo, grade) = match (seen, &v) {
                    _ if over.is_some() => (over.map_or(0, |o| *o).to_string(), "null".to_owned(), 'C'),
                    (Some(s), _) => (s.0.to_string(), s.1.to_string(), 'C'),
                    (None, Verdict::Predicted) => (after.0.to_string(), after.1.to_string(), 'I'),
                    (None, _) => ("null".to_owned(), "null".to_owned(), 'U'),
                };
                edges.push(format!(
                    "{{\"s\":{},\"r\":{ri},\"k\":{k},\"e\":{e},\"to\":{to},\"focus\":{fo},\"g\":\"{grade}\",\"static\":\"{cls}\",\"pressed\":{pressed}{}}}",
                    r.state,
                    if over.is_some() { ",\"key_scan_override\":true" } else { "" }
                ));
            }
        }
    }
    edges
}

/// The JSON text of the graph with its evidence.
#[must_use]
pub fn to_json(g: &FlatGraph, ev: &Evidence) -> String {
    let mut o = String::new();
    let _ = write!(
        o,
        "{{\n\"schema\":\"emu.flat_graph/1\",\n\"board\":\"{}\",\n\"state_byte\":\"{:#x}\",\n\"focus_byte\":\"{:#x}\",\n\"state_table\":\"{:#x}\",\n\"records\":{},\n\"event_table\":\"{:#x}\",\n\"events\":{},\n\"loop_head\":\"{:#x}\",\n",
        ev.board,
        g.state,
        g.focus,
        g.table.base,
        g.table.recs.len(),
        g.jt.base,
        g.jt.count,
        g.head
    );
    o.push_str("\"grades\":\"C = confirmed by a run, I = static inference, U = unknown\",\n\"states\":[\n");
    let st: Vec<String> = g
        .table
        .recs
        .iter()
        .map(|r| {
            let links: Vec<String> = r.rows.iter().map(|w| w.link.to_string()).collect();
            let ram = r.rows.iter().filter(|w| w.keys.is_none() && w.keys_ptr != 0).count();
            format!(
                "{{\"state\":{},\"rows\":{},\"enter\":\"{:#x}\",\"leave\":\"{:#x}\",\"flags\":{},\"links\":[{}],\"ram_key_arrays\":{ram}}}",
                r.state, r.rows.len(), r.enter, r.leave, r.flags, links.join(",")
            )
        })
        .collect();
    o.push_str(&st.join(",\n"));
    o.push_str("\n],\n\"edges\":[\n");
    let edges = edges_json(g, ev);
    o.push_str(&edges.join(",\n"));
    o.push_str("\n],\n\"autonomous_store_sites\":[");
    let a: Vec<String> = ev
        .autonomous
        .iter()
        .map(|(s, v)| format!("{{\"site\":\"{s:#x}\",\"value\":{}}}", v.map_or("null".into(), |v| v.to_string())))
        .collect();
    o.push_str(&a.join(","));
    o.push_str("]\n}\n");
    o
}
