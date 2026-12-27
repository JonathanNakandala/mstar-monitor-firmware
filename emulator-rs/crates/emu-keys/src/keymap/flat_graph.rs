//! Flat UI-state model: the state-record table (stride 0x1c, one record per UI state), its window rows (stride 0x30)
//! with their per-key event arrays, and the event handlers behind the dispatcher's jump table. Found by data (the record
//! table) and by code anchors (the jump table, the state byte). Layout [C, KTC and GP27U, little endian]:
//!
//! record: `+8` row array pointer, `+0xc` row count, `+0x10` and `+0x14` callbacks, `+0x18` halfword flags.
//! row: `+6` link byte (the state a row enters), `+0x10` pointer to seven event words, one per key index.

#![allow(clippy::many_single_char_names)]

use super::anchors::{Anchors, JumpTable};
use super::flat_edges::{Outcome, build_cells};
use super::flat_ops::Program;
use super::flat_paths::{Cfg, Path, Val, explore, linear_regs};
use super::image::AppImage;
use std::collections::BTreeMap;

/// Bytes per state record.
pub const REC_STRIDE: u32 = 0x1c;
/// Row layout: stride and the offsets of the link byte and of the event-array pointer.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RowLayout {
    /// Bytes per row.
    pub stride: u32,
    /// Offset of the link byte.
    pub link: u32,
    /// Offset of the event-array pointer.
    pub keys: u32,
}

/// The layouts tried: KTC and GP27U (`0x30`, key pointer at `0x10`), Dough (`0x2c`, key pointer at `0xc`).
pub const LAYOUTS: [RowLayout; 2] =
    [RowLayout { stride: 0x30, link: 6, keys: 0x10 }, RowLayout { stride: 0x2c, link: 6, keys: 0x0c }];
/// Key indexes carried by an event array.
pub const KEYS: usize = 7;

/// A window row of a state.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Row {
    /// Address of the row.
    pub addr: u32,
    /// Link byte at `+6`: the state this row opens (6 is the idle value and means no child).
    pub link: u8,
    /// Address of the event array (`+0x10`), 0 when none.
    pub keys_ptr: u32,
    /// The seven event words, when the array lies in the image (RAM-resident arrays are not readable offline).
    pub keys: Option<[u32; KEYS]>,
}

/// A state record.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StateRec {
    /// The UI state value (index in the table).
    pub state: u8,
    /// Enter callback (`+0x10`).
    pub enter: u32,
    /// Second callback (`+0x14`).
    pub leave: u32,
    /// Flags halfword (`+0x18`).
    pub flags: u16,
    /// The window rows.
    pub rows: Vec<Row>,
}

/// The state-record table.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StateTable {
    /// The row layout that decoded.
    pub layout: RowLayout,
    /// Address of record 0.
    pub base: u32,
    /// Records, state value = index.
    pub recs: Vec<StateRec>,
}

/// Why the flat graph could not be decoded.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FlatError {
    /// No run of at least 12 state records.
    NoStateTable,
    /// No jump table whose handlers write the state byte.
    NoDispatcher,
}

fn rec_ok(img: &AppImage<'_>, a: u32, l: &RowLayout) -> bool {
    let (Some(p), Some(c)) = (img.u32(a + 8), img.u32(a + 12)) else { return false };
    img.is_ptr(p) && (1..=64).contains(&c) && img.contains(p + l.stride * c - 1)
}

fn read_rec(img: &AppImage<'_>, state: u8, a: u32, l: &RowLayout) -> Option<StateRec> {
    let (p, c) = (img.u32(a + 8)?, img.u32(a + 12)?);
    let rows = (0..c)
        .map(|i| {
            let addr = p + l.stride * i;
            let keys_ptr = img.u32(addr + l.keys).unwrap_or(0);
            let keys = img.contains(keys_ptr).then(|| {
                let mut k = [0u32; KEYS];
                for (j, w) in k.iter_mut().enumerate() {
                    *w = img.u32(keys_ptr + 4 * j as u32).unwrap_or(0);
                }
                k
            });
            Row { addr, link: img.u8(addr + l.link).unwrap_or(0), keys_ptr, keys }
        })
        .collect();
    Some(StateRec { state, enter: img.u32(a + 0x10)?, leave: img.u32(a + 0x14)?, flags: img.u16(a + 0x18)?, rows })
}

fn run_at(img: &AppImage<'_>, l: &RowLayout) -> Option<(u32, usize)> {
    let mut best: Option<(u32, usize)> = None;
    let mut a = img.base().next_multiple_of(4);
    while a.saturating_add(REC_STRIDE) <= img.end() {
        let mut n = 0usize;
        while rec_ok(img, a + REC_STRIDE * n as u32, l) {
            n += 1;
        }
        if n >= 12 {
            if best.is_none_or(|(_, m)| n > m) {
                best = Some((a, n));
            }
            a += REC_STRIDE * n as u32;
        } else {
            a += 4;
        }
    }
    best
}

/// Finds the longest run (at least 12) of valid state records by data scan, under each row layout; the layout whose rows
/// have the most readable event arrays wins.
///
/// # Errors
/// [`FlatError::NoStateTable`] when no run qualifies.
pub fn find_state_table(img: &AppImage<'_>) -> Result<StateTable, FlatError> {
    let mut best: Option<(usize, StateTable)> = None;
    for l in &LAYOUTS {
        let Some((base, n)) = run_at(img, l) else { continue };
        let recs: Vec<StateRec> =
            (0..n).filter_map(|i| read_rec(img, i as u8, base + REC_STRIDE * i as u32, l)).collect();
        let readable = recs
            .iter()
            .flat_map(|r| r.rows.iter())
            .filter(|w| w.keys.is_some_and(|k| k.iter().all(|e| *e < 0x100)))
            .count();
        if best.as_ref().is_none_or(|(s, _)| readable > *s) {
            best = Some((readable, StateTable { layout: *l, base, recs }));
        }
    }
    best.map(|b| b.1).ok_or(FlatError::NoStateTable)
}

/// The address range holding the constant state tables: from the lowest row array to the end of the record table.
fn rom_range(t: &StateTable) -> (u32, u32) {
    let lo = t.recs.iter().filter_map(|r| r.rows.first()).map(|r| r.addr).min().map_or(t.base, |a| a.min(t.base));
    let hi = t.recs.iter().filter_map(|r| r.rows.last()).map(|r| r.addr + t.layout.stride).max().unwrap_or(0);
    (lo, hi.max(t.base + REC_STRIDE * t.recs.len() as u32))
}

/// One event handler: where it starts and the paths through it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Handler {
    /// Entry address (the jump table's case target).
    pub entry: u32,
    /// Paths found.
    pub paths: Vec<Path>,
}

/// The decoded flat model.
#[derive(Clone, Debug)]
pub struct FlatGraph {
    /// The state records.
    pub table: StateTable,
    /// UI state byte address.
    pub state: u32,
    /// Focus byte address (state + 1).
    pub focus: u32,
    /// The dispatcher's jump table (event number to handler).
    pub jt: JumpTable,
    /// Loop head of the dispatcher.
    pub head: u32,
    /// Handlers by event number (paths with the state and focus open; the path count is capped, see `capped`).
    pub handlers: BTreeMap<u32, Handler>,
    /// Outcomes of every `(state, row, event)` cell the readable event arrays name, explored with the state and focus known.
    pub cells: BTreeMap<(u8, u8, u32), Vec<Outcome>>,
}

fn handlers_of(
    img: &AppImage<'_>,
    prog: &Program,
    cfg: &Cfg<'_>,
    jt: &JumpTable,
    regs: &[Val],
) -> BTreeMap<u32, Handler> {
    let mut by_entry: BTreeMap<u32, Vec<Path>> = BTreeMap::new();
    let mut out = BTreeMap::new();
    for e in 0..jt.count {
        let Some(entry) = img.u32(jt.base + 4 * e) else { continue };
        let paths = by_entry.entry(entry).or_insert_with(|| explore(prog, cfg, entry, regs)).clone();
        out.insert(e, Handler { entry, paths });
    }
    out
}

fn writes(h: &BTreeMap<u32, Handler>) -> usize {
    h.values().filter(|x| x.paths.iter().any(|p| matches!(p.effect, super::flat_paths::Effect::Goto { .. }))).count()
}

/// Decodes the flat model: the state table by data, then the jump table (from `anchors`, with the state byte at `state`)
/// whose handlers write the state byte most.
///
/// # Errors
/// [`FlatError`] when the state table or the dispatcher is not found.
pub fn decode(img: &AppImage<'_>, prog: &Program, anchors: &Anchors, state: u32) -> Result<FlatGraph, FlatError> {
    let table = find_state_table(img)?;
    let mut writers: Vec<u32> =
        anchors.stores.iter().filter(|s| s.addr == state).filter_map(|s| prog.function_start(s.site)).collect();
    writers.sort_unstable();
    writers.dedup();
    let mut best: Option<(FlatGraph, Vec<Val>, Cfg<'_>)> = None;
    let mut score = 0;
    for jt in anchors.jump_tables.iter().filter(|j| (16..=128).contains(&j.count)) {
        let Some(start) = prog.function_start(jt.site) else { continue };
        let mut cfg = Cfg {
            state,
            focus: state + 1,
            head: 0,
            known: None,
            rom: Some((*img, rom_range(&table))),
            writers: &writers,
        };
        let (regs, head) = linear_regs(prog, &cfg, start, jt.site);
        let Some(head) = head else { continue };
        cfg.head = head;
        let handlers = handlers_of(img, prog, &cfg, jt, &regs);
        let s = writes(&handlers);
        if s > score {
            score = s;
            let g = FlatGraph {
                table: table.clone(),
                state,
                focus: state + 1,
                jt: *jt,
                head,
                handlers,
                cells: BTreeMap::new(),
            };
            best = Some((g, regs, cfg));
        }
    }
    let (mut g, regs, cfg) = best.ok_or(FlatError::NoDispatcher)?;
    g.cells = build_cells(img, prog, &cfg, &regs, &g);
    Ok(g)
}

/// The state byte address the code indexes the string page table with (method), the top candidate.
#[must_use]
pub fn guess_state_byte(img: &AppImage<'_>, anchors: &Anchors) -> Option<u32> {
    use super::flat::{page_tables, state_candidates, string_tables};
    let st = string_tables(img);
    let pt = page_tables(img, &st);
    state_candidates(anchors, &pt).first().map(|c| c.0)
}

/// A single-purpose map for tests and reports: handler entries by event.
#[must_use]
pub fn entries(g: &FlatGraph) -> BTreeMap<u32, u32> {
    g.handlers.iter().map(|(e, h)| (*e, h.entry)).collect()
}
