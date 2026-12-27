//! SMT-LIB2 `QF_BV` printer: `define-fun`s for the sub-terms used more than once, then one `define-fun` per output.

use crate::term::{Node, node};
use std::collections::{BTreeSet, HashMap};
use std::fmt::Write;

/// The SMT-LIB sort of a width (0 is Bool).
#[must_use]
pub fn sort(width: u32) -> String {
    if width == 0 { "Bool".to_string() } else { format!("(_ BitVec {width})") }
}

fn constant(v: u64, width: u32) -> String {
    if width.is_multiple_of(4) {
        format!("#x{v:0w$x}", w = (width / 4) as usize)
    } else {
        format!("#b{v:0w$b}", w = width as usize)
    }
}

fn children(n: &Node) -> Vec<u32> {
    match n {
        Node::Const(_) | Node::Var(_) => vec![],
        Node::Un(_, a) | Node::Ext(_, _, a) | Node::Extract(_, _, a) => vec![*a],
        Node::Bin(_, a, b) | Node::Cmp(_, a, b) => vec![*a, *b],
        Node::Ite(c, a, b) => vec![*c, *a, *b],
    }
}

#[allow(clippy::many_single_char_names)] // operator, operands and width of one node
/// Text of node `id`; a node in `names` prints as its name unless it is the one being defined (`top`).
fn expr(id: u32, names: &HashMap<u32, String>, top: bool) -> String {
    if !top && let Some(n) = names.get(&id) {
        return n.clone();
    }
    let Some((n, w)) = node(id) else { return String::from("<bad-id>") };
    let e = |c: u32| expr(c, names, false);
    match n {
        Node::Const(v) => constant(v, w),
        Node::Var(s) => s,
        Node::Un(op, a) => format!("({op} {})", e(a)),
        Node::Bin(op, a, b) | Node::Cmp(op, a, b) => format!("({op} {} {})", e(a), e(b)),
        Node::Ite(c, a, b) => format!("(ite {} {} {})", e(c), e(a), e(b)),
        Node::Ext(op, by, a) => format!("((_ {op} {by}) {})", e(a)),
        Node::Extract(hi, lo, a) => format!("((_ extract {hi} {lo}) {})", e(a)),
    }
}

/// The `define-fun` lines for `outputs` (name, term id). Shared inner nodes are named `<prefix><n>` and defined first.
/// The prefix keeps them apart from other `t<id>` names when both sides live in one file.
#[must_use]
pub fn render(outputs: &[(String, u32)], prefix: &str) -> String {
    let mut uses: HashMap<u32, u32> = HashMap::new();
    let mut seen: BTreeSet<u32> = BTreeSet::new();
    let mut stack: Vec<u32> = outputs.iter().map(|(_, id)| *id).collect();
    while let Some(id) = stack.pop() {
        if !seen.insert(id) {
            continue;
        }
        if let Some((n, _)) = node(id) {
            for c in children(&n) {
                *uses.entry(c).or_insert(0) += 1;
                stack.push(c);
            }
        }
    }
    let mut names: HashMap<u32, String> = HashMap::new();
    // Numbered in definition order, not by arena id, so a fragment is the same whatever was built before it.
    for &id in &seen {
        let leaf = matches!(node(id), Some((Node::Const(_) | Node::Var(_), _)));
        if !leaf && uses.get(&id).copied().unwrap_or(0) > 1 {
            names.insert(id, format!("{prefix}{}", names.len() + 1));
        }
    }
    let mut out = String::new();
    for &id in &seen {
        if let (Some(name), Some((_, w))) = (names.get(&id), node(id)) {
            let _ = writeln!(out, "(define-fun {name} () {} {})", sort(w), expr(id, &names, true));
        }
    }
    for (name, id) in outputs {
        let w = node(*id).map_or(0, |(_, w)| w);
        let _ = writeln!(out, "(define-fun {name} () {} {})", sort(w), expr(*id, &names, false));
    }
    out
}
