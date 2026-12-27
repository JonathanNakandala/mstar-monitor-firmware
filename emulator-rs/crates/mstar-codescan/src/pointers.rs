//! Addresses of functions and texts that lie in the data, and addresses of functions that the code builds.

use crate::program::Program;
use crate::walk::Walk;
use crate::{RefKind, StartKind, Text};

/// The longest jump table that is followed.
const JUMP_TABLE: usize = 1024;

/// A word in the data that holds an address of the application.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Pointer {
    /// Offset of the word.
    pub at: usize,
    /// The offset it points to.
    pub to: usize,
    /// Offset of the first word of the row of pointers it belongs to.
    pub table: usize,
}

fn target(program: &Program, at: usize, base: u32) -> Option<usize> {
    program.inside(program.word(at)?.checked_sub(base)?)
}

/// Starts at every function whose address is known from a word in the data or from the code; with `stack_only` at those
/// that set up a stack frame. True if there was a new one.
pub(crate) fn follow(walk: &mut Walk, base: u32, stack_only: bool) -> bool {
    let before = walk.starts.len();
    follow_jump_tables(walk, base);
    let code = walk.extent();
    let built = walk.refs.iter().filter(|r| r.kind == RefKind::Built);
    let mut found: Vec<usize> = built.filter_map(|r| walk.program.inside(r.value.checked_sub(base)?)).collect();
    found.extend(rows(walk, base).iter().flatten().map(|p| p.1));
    found.retain(|to| code.contains(to) && !walk.starts.contains_key(to));
    found.sort_unstable();
    found.dedup();
    for to in found {
        let program = walk.program;
        let good = if program.sets_up_stack(to) {
            walk.is_free(to) || walk.is_insn(to)
        } else {
            !stack_only && walk.is_free(to) && walk.is_behind_end(to)
        };
        if good && program.reads_as_code(to) {
            walk.start(to, StartKind::Pointer);
            walk.drain();
        }
    }
    follow_jump_tables(walk, base);
    walk.starts.len() > before
}

/// The cases of a `switch` belong to the function that jumps through the table.
fn follow_jump_tables(walk: &mut Walk, base: u32) {
    let code = walk.extent();
    loop {
        let tables = std::mem::take(&mut walk.tables);
        if tables.is_empty() {
            return;
        }
        for table in &tables {
            let Some(first) = table.checked_sub(base).map(|v| v as usize) else { continue };
            for at in (first..).step_by(4).take(JUMP_TABLE) {
                match target(walk.program, at, base) {
                    Some(to) if code.contains(&to) => walk.follow(to),
                    _ => break,
                }
            }
        }
        walk.drain();
    }
}

/// Rows of neighbouring words outside the code that point into the application: `(place, target)`.
fn rows(walk: &Walk, base: u32) -> Vec<Vec<(usize, usize)>> {
    let mut out: Vec<Vec<(usize, usize)>> = Vec::new();
    for at in (0..walk.program.len()).step_by(4) {
        if walk.reached_any(at, at + 4) {
            continue;
        }
        let Some(to) = target(walk.program, at, base) else { continue };
        match out.last_mut() {
            Some(row) if row.last().is_some_and(|p| p.0 + 4 == at) => row.push((at, to)),
            _ => out.push(vec![(at, to)]),
        }
    }
    out
}

/// The words that point to the start of a text or of a function.
pub(crate) fn list(walk: &Walk, base: u32, texts: &[Text]) -> Vec<Pointer> {
    let known = |to: usize| walk.starts.contains_key(&to) || texts.binary_search_by_key(&to, |t| t.start).is_ok();
    rows(walk, base)
        .iter()
        .flat_map(|row| {
            let table = row.first().map_or(0, |p| p.0);
            row.iter().filter(|p| known(p.1)).map(move |&(at, to)| Pointer { at, to, table })
        })
        .collect()
}
