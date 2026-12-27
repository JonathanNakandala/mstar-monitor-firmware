//! Grading of the edge table against the real key walks of [`super::real`]: a verdict per edge, counts, and
//! the table text with the verdicts added. Ids and numbers only.

#![allow(
    clippy::many_single_char_names,
    clippy::cast_possible_truncation,
    clippy::cast_sign_loss,
    clippy::too_many_lines
)]

use super::real::{Edge, Walks};
use std::collections::BTreeMap;
use std::fmt::Write;

/// How a table edge fared against the real presses.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Verdict {
    /// A real press ended where the table says.
    Confirmed,
    /// A real press ended elsewhere.
    Contradicted((u8, u8)),
    /// No real press reached the cell.
    StaticOnly,
}

/// Counts of [`annotate`].
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Counts {
    /// Table edges seen.
    pub edges: usize,
    /// Table edges whose target state differs from their own.
    pub changing: usize,
    /// Changing edges a real press confirmed.
    pub changing_confirmed: usize,
    /// Changing edges a real press ended elsewhere.
    pub changing_contradicted: usize,
    /// Changing edges no real press reached.
    pub changing_static: usize,
    /// Non-changing edges confirmed.
    pub other_confirmed: usize,
    /// Non-changing edges contradicted.
    pub other_contradicted: usize,
    /// Real edges from states the table does not list.
    pub outside: usize,
}

fn field(line: &str, key: &str) -> Option<i64> {
    let p = line.find(&format!("\"{key}\":"))? + key.len() + 3;
    let rest = &line[p..];
    let end = rest.find([',', '}'])?;
    rest[..end].parse().ok()
}

/// The edge table text with a `real` verdict on each edge line and the counts in the header. Returns the new text and the
/// counts; `outside` lists the real edges whose state is not a table state (the second record table's pages).
#[must_use]
pub fn annotate(table: &str, walks: &[&Walks]) -> (String, Counts) {
    let mut real: BTreeMap<(u8, u8, u8), (u8, u8)> = BTreeMap::new();
    for e in walks
        .iter()
        .flat_map(|w| w.edges.iter())
        .filter(|e| !e.raced)
        .filter(|e| e.accepted || (e.to_state, e.to_focus) != (e.state, e.focus))
    {
        real.entry((e.state, e.focus, e.key)).or_insert((e.to_state, e.to_focus));
    }
    let mut states = std::collections::BTreeSet::new();
    let mut c = Counts::default();
    let mut out = String::new();
    for l in table.lines() {
        let (Some(s), Some(r), Some(k)) = (field(l, "s"), field(l, "r"), field(l, "k")) else {
            out.push_str(l);
            out.push('\n');
            continue;
        };
        states.insert(s as u8);
        let to = field(l, "to");
        let changing = to.is_some_and(|t| t != s);
        let v = match real.get(&(s as u8, r as u8, k as u8)) {
            None => Verdict::StaticOnly,
            Some(o) => match (to, field(l, "focus")) {
                (Some(t), f) if t == i64::from(o.0) && f.is_none_or(|f| f == i64::from(o.1) || changing) => {
                    Verdict::Confirmed
                }
                _ => Verdict::Contradicted(*o),
            },
        };
        c.edges += 1;
        match (changing, v) {
            (true, Verdict::Confirmed) => c.changing_confirmed += 1,
            (true, Verdict::Contradicted(_)) => c.changing_contradicted += 1,
            (true, Verdict::StaticOnly) => c.changing_static += 1,
            (false, Verdict::Confirmed) => c.other_confirmed += 1,
            (false, Verdict::Contradicted(_)) => c.other_contradicted += 1,
            (false, Verdict::StaticOnly) => {}
        }
        c.changing += usize::from(changing);
        let tail = l.trim_end_matches(',');
        let comma = if l.ends_with(',') { "," } else { "" };
        let body = tail.trim_end_matches('}');
        let extra = match v {
            Verdict::Confirmed => ",\"real\":true,\"real_verdict\":\"confirmed\"".to_owned(),
            Verdict::Contradicted(o) => {
                format!(",\"real\":false,\"real_verdict\":\"contradicted\",\"real_to\":[{},{}]", o.0, o.1)
            }
            Verdict::StaticOnly => ",\"real\":false,\"real_verdict\":\"static-only\"".to_owned(),
        };
        let _ = writeln!(out, "{body}{extra}}}{comma}");
    }
    let outside: Vec<&Edge> =
        walks.iter().flat_map(|w| w.edges.iter()).filter(|e| !states.contains(&e.state)).collect();
    c.outside = outside.len();
    let n = [
        ("edges", c.edges),
        ("changing", c.changing),
        ("changing_confirmed", c.changing_confirmed),
        ("changing_contradicted", c.changing_contradicted),
        ("changing_static_only", c.changing_static),
        ("other_confirmed", c.other_confirmed),
        ("other_contradicted", c.other_contradicted),
        ("outside_table_edges", c.outside),
    ];
    let fields: Vec<String> = n.iter().map(|(k, v)| format!("\"{k}\":{v}")).collect();
    let head = format!("\"real_counts\":{{{}}},\n", fields.join(","));
    let mut text = out.replacen("\"states\":[", &format!("{head}\"states\":["), 1);
    let rows: Vec<String> = outside
        .iter()
        .map(|e| {
            format!(
                "{{\"s\":{},\"r\":{},\"k\":{},\"to\":{},\"focus\":{}}}",
                e.state, e.focus, e.key, e.to_state, e.to_focus
            )
        })
        .collect();
    text = text.replacen(
        "\"autonomous_store_sites\":[",
        &format!("\"real_outside_table\":[{}],\n\"autonomous_store_sites\":[", rows.join(",")),
        1,
    );
    (text, c)
}
