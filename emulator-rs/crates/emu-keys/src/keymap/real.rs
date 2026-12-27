//! Real key walks of the flat-state boards: the text fixture of a depth-first walk recorded on the machine with
//! real button events (no poke), its schedule, and the grading of the edge table against it. Ids and numbers only.
//!
//! Fixture lines: `board ID`, `image NAME`, `state HEX`, `keyidx HEX`, `names A,B,..`, `plug 0`,
//! `node N parent P key K press T release T2 check C at S F` and
//! `edge N S F K S2 F2 press T release T2 check C acc A` (states in hex, focus and keys in decimal, ticks virtual).

#![allow(
    clippy::indexing_slicing,
    clippy::many_single_char_names,
    clippy::cast_possible_truncation,
    clippy::cast_sign_loss,
    clippy::too_many_lines,
    clippy::assigning_clones
)]

use std::collections::BTreeMap;

/// A node: the machine state `(state, focus)` after a real key press (or at the start, node 0) with its virtual times.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Node {
    /// Node number (0 is the start).
    pub id: u32,
    /// Parent node number, -1 for the start.
    pub parent: i64,
    /// Key index pressed to reach the node (none for the start).
    pub key: Option<u8>,
    /// Tick of the press (virtual ticks since the boot target).
    pub press: u64,
    /// Tick of the release.
    pub release: u64,
    /// Tick at which `state` and `focus` were read.
    pub check: u64,
    /// State byte after the step.
    pub state: u8,
    /// Focus byte after the step.
    pub focus: u8,
}

/// One real press from a node: key index and the `(state, focus)` it left after settling.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Edge {
    /// Node the press started from.
    pub node: u32,
    /// State byte after the step.
    pub state: u8,
    /// Focus byte after the step.
    pub focus: u8,
    /// Key index pressed to reach the node (none for the start).
    pub key: u8,
    /// State byte after the press.
    pub to_state: u8,
    /// Focus byte after the press.
    pub to_focus: u8,
    /// Tick of the press (virtual ticks since the boot target).
    pub press: u64,
    /// Tick of the release.
    pub release: u64,
    /// Tick at which `state` and `focus` were read.
    pub check: u64,
    /// The scan accepted the key (a change or a key index showed).
    pub accepted: bool,
    /// The state left on its own timer within a pass of the press: the press is no evidence of the edge.
    pub raced: bool,
}

/// A parsed fixture.
#[derive(Clone, Debug, Default)]
pub struct Walks {
    /// Board id.
    pub board: String,
    /// Image name (file stem).
    pub image: String,
    /// Address of the state byte.
    pub state_addr: u32,
    /// Address of the key index byte.
    pub key_addr: u32,
    /// Key index to `key_press_*` suffix.
    pub names: Vec<String>,
    /// Nodes in file order.
    pub nodes: Vec<Node>,
    /// Edges in file order.
    pub edges: Vec<Edge>,
    /// The walk plugs a source at tick 0 (false: the board starts with no source).
    pub plug: bool,
}

fn hexs(s: &str) -> Result<u32, String> {
    u32::from_str_radix(s.trim_start_matches("0x"), 16).map_err(|e| format!("{s}: {e}"))
}

fn num<T: std::str::FromStr>(s: &str) -> Result<T, String> {
    s.parse().map_err(|_| format!("bad number {s}"))
}

/// Parses a fixture.
///
/// # Errors
/// A line with a wrong shape or a number that does not parse.
pub fn parse(text: &str) -> Result<Walks, String> {
    let mut w = Walks::default();
    for l in text.lines().map(str::trim).filter(|l| !l.is_empty() && !l.starts_with('#')) {
        let t: Vec<&str> = l.split_whitespace().collect();
        match (t[0], t.len()) {
            ("board", 2) => w.board = t[1].to_owned(),
            ("image", 2) => w.image = t[1].to_owned(),
            ("state", 2) => w.state_addr = hexs(t[1])?,
            ("keyidx", 2) => w.key_addr = hexs(t[1])?,
            ("names", 2) => w.names = t[1].split(',').map(str::to_owned).collect(),
            ("plug", 2) => w.plug = true,
            ("noplug", 1) | ("control", 7) => {}
            ("node", 15) => w.nodes.push(Node {
                id: num(t[1])?,
                parent: num(t[3])?,
                key: t[5].parse().ok(),
                press: num(t[7])?,
                release: num(t[9])?,
                check: num(t[11])?,
                state: hexs(t[13])? as u8,
                focus: num(t[14])?,
            }),
            ("edge", 15 | 17) => w.edges.push(Edge {
                node: num(t[1])?,
                state: hexs(t[2])? as u8,
                focus: num(t[3])?,
                key: num(t[4])?,
                to_state: hexs(t[5])? as u8,
                to_focus: num(t[6])?,
                press: num(t[8])?,
                release: num(t[10])?,
                check: num(t[12])?,
                accepted: t[14] == "1",
                raced: t.get(16) == Some(&"1"),
            }),
            _ => return Err(format!("unknown line: {l}")),
        }
    }
    Ok(w)
}

impl Walks {
    /// The event schedule that reaches `node` from a fresh boot: the source plug at tick 0, then a press and a release per
    /// ancestor step, as `(tick, event name)`.
    #[must_use]
    pub fn schedule(&self, node: u32) -> Vec<(u64, String)> {
        let by: BTreeMap<u32, &Node> = self.nodes.iter().map(|n| (n.id, n)).collect();
        let mut chain = Vec::new();
        let mut cur = by.get(&node).copied();
        while let Some(n) = cur {
            if let Some(k) = n.key {
                chain.push((n.press, format!("key_press_{}", self.names[usize::from(k)])));
                chain.push((n.release, "key_release_all".to_owned()));
            }
            cur = by.get(&(n.parent as u32)).copied().filter(|_| n.parent >= 0);
        }
        chain.sort_by_key(|e| e.0);
        if self.plug {
            chain.insert(0, (0, "source_plug_dp1".to_owned()));
        }
        chain
    }

    /// The schedule of one edge: the node's schedule plus the edge's own press and release.
    #[must_use]
    pub fn edge_schedule(&self, e: &Edge) -> Vec<(u64, String)> {
        let mut s = self.schedule(e.node);
        s.push((e.press, format!("key_press_{}", self.names[usize::from(e.key)])));
        s.push((e.release, "key_release_all".to_owned()));
        s
    }

    /// `events` text of a schedule for `emu.events/1`.
    #[must_use]
    pub fn events_json(sched: &[(u64, String)]) -> String {
        let ev: Vec<String> =
            sched.iter().map(|(t, e)| format!("{{\"at\":{{\"ticks\":{t}}},\"event\":\"{e}\"}}")).collect();
        format!("{{\"schema\":\"emu.events/1\",\"events\":[{}]}}", ev.join(","))
    }
}

pub use super::real_grade::{Counts, Verdict, annotate};
