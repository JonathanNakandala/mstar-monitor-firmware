//! Code anchors: patterns in the instruction stream that name a table's base, stride and bound, so the data scan can be
//! cross-checked against what the code itself indexes. Linear sweep with `emu-aeon-decode`; instructions are read from
//! the rendered text and reduced to the few forms the patterns need. Nothing is executed.

use super::image::AppImage;
use emu_aeon_decode::{Insn, decode};
use emu_core::Addr;

/// Reduced instruction forms (register numbers, immediates already extended).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Op {
    Movhi(u8, i64),
    Movi(u8, i64),
    Ori0(u8, i64),
    Addi(u8, u8, i64),
    Add(u8, u8, u8),
    Mul(u8, u8, u8),
    Slli(u8, u8, u32),
    Load(u8, i64, u8),
    Store(u8, i64, u8),
    Jr(u8),
    GtuImm(u8, i64),
    Other,
}

/// A table access `base + index * stride` followed by a load at `field`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct IndexedTable {
    /// Address of the load instruction.
    pub site: u32,
    /// Table base when it is a constant in the code; `None` when the base is a variable (a pointer loaded from memory).
    pub base: Option<u32>,
    /// Bytes per row.
    pub stride: u32,
    /// Byte offset of the loaded field in the row.
    pub field: i64,
}

/// A bounds-checked jump table: `jr [base + index * 4]` after a compare against `count - 1`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct JumpTable {
    /// Address of the `jr`.
    pub site: u32,
    /// Table base.
    pub base: u32,
    /// Entries (the compare bound plus one).
    pub count: u32,
}

/// Everything one sweep found.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Anchors {
    /// Indexed table accesses.
    pub indexed: Vec<IndexedTable>,
    /// Jump tables.
    pub jump_tables: Vec<JumpTable>,
    /// Load sites whose absolute address is one of the requested targets.
    pub abs_loads: Vec<(u32, u32)>,
    /// Stores to a constant address in the `targets` of [`sweep`]: site, address, constant stored if known.
    pub stores: Vec<StoreSite>,
    /// Word-indexed table reads (stride 4) whose index is a load from a constant address: site, table base, the
    /// address the index came from.
    pub index_sources: Vec<(u32, u32, u32)>,
}

/// A store to a constant address.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct StoreSite {
    /// Address of the store instruction.
    pub site: u32,
    /// The constant address stored to.
    pub addr: u32,
    /// The stored value when the source register holds a constant.
    pub value: Option<i64>,
}

fn reg(s: &str) -> Option<u8> {
    s.strip_prefix('r')?.parse().ok()
}

fn imm(s: &str) -> Option<i64> {
    let (neg, t) = s.strip_prefix('-').map_or((false, s), |t| (true, t));
    let v = t.strip_prefix("0x").map_or_else(|| t.parse::<i64>().ok(), |h| i64::from_str_radix(h, 16).ok())?;
    Some(if neg { -v } else { v })
}

fn mem(s: &str) -> Option<(i64, u8)> {
    let (o, r) = s.trim_end_matches(',').split_once('(')?;
    Some((imm(o)?, reg(r.trim_end_matches(')'))?))
}

fn reduce(insn: &Insn) -> Op {
    reduce_opt(insn).unwrap_or(Op::Other)
}

fn reduce_opt(insn: &Insn) -> Option<Op> {
    let text = insn.to_string();
    let (head, rest) = text.split_once(' ')?;
    let mn = head.rsplit('.').next().unwrap_or(head);
    let o: Vec<&str> = rest.split(',').map(str::trim).filter(|s| !s.is_empty()).collect();
    let r = |i: usize| o.get(i).and_then(|s| reg(s));
    let n = |i: usize| o.get(i).and_then(|s| imm(s));
    match (mn, o.len()) {
        ("movhi", 2) => r(0).zip(n(1)).map(|(d, v)| Op::Movhi(d, v)),
        ("movi", 2) => r(0).zip(n(1)).map(|(d, v)| Op::Movi(d, v)),
        ("ori", 3) if r(1) == Some(0) => r(0).zip(n(2)).map(|(d, v)| Op::Ori0(d, v)),
        ("addi", 2) => r(0).zip(n(1)).map(|(d, v)| Op::Addi(d, d, v)),
        ("addi", 3) => Some(Op::Addi(r(0)?, r(1)?, n(2)?)),
        ("add", 2) => r(0).zip(r(1)).map(|(d, b)| Op::Add(d, d, b)),
        ("add", 3) => Some(Op::Add(r(0)?, r(1)?, r(2)?)),
        ("mul" | "muls", 3) => Some(Op::Mul(r(0)?, r(1)?, r(2)?)),
        ("slli", 3) => Some(Op::Slli(r(0)?, r(1)?, n(2)? as u32)),
        ("lwz" | "lhz" | "lbz" | "lhs" | "lbs", 2) => mem(o.get(1)?).zip(r(0)).map(|((off, a), d)| Op::Load(d, off, a)),
        ("sb" | "sh" | "sw", 2) => mem(o.first()?).zip(r(1)).map(|((off, a), v)| Op::Store(v, off, a)),
        ("jr", 1) => r(0).map(Op::Jr),
        ("bgtui" | "sfgtui", 2 | 3) => r(0).zip(n(1)).map(|(a, v)| Op::GtuImm(a, v)),
        _ => None,
    }
}

fn dest(op: Op) -> Option<u8> {
    match op {
        Op::Movhi(d, _) | Op::Movi(d, _) | Op::Ori0(d, _) | Op::Addi(d, ..) | Op::Add(d, ..) | Op::Mul(d, ..) => {
            Some(d)
        }
        Op::Slli(d, ..) | Op::Load(d, ..) => Some(d),
        _ => None,
    }
}

/// How far back a pattern looks.
const LOOKBACK: usize = 16;

fn const_of(win: &[Op], before: usize, r: u8) -> Option<i64> {
    let i = (before.saturating_sub(LOOKBACK)..before).rev().find(|i| win.get(*i).copied().and_then(dest) == Some(r))?;
    match *win.get(i)? {
        Op::Movhi(_, v) => Some(v << 16),
        Op::Movi(_, v) | Op::Ori0(_, v) => Some(v),
        Op::Addi(_, a, v) => const_of(win, i, a).map(|c| c + v),
        _ => None,
    }
}

fn def_of(win: &[Op], before: usize, r: u8) -> Option<(usize, Op)> {
    let i = (before.saturating_sub(LOOKBACK)..before).rev().find(|i| win.get(*i).copied().and_then(dest) == Some(r))?;
    win.get(i).map(|o| (i, *o))
}

fn stride_of(win: &[Op], before: usize, r: u8) -> Option<u32> {
    match def_of(win, before, r)? {
        (i, Op::Mul(_, _, k)) => const_of(win, i, k).and_then(|s| u32::try_from(s).ok()),
        (_, Op::Slli(_, _, k)) if k < 16 => Some(1 << k),
        _ => None,
    }
}

/// The constant address the index of a stride-4 indexed access was loaded from: `ra` = base + (src << 2), src = load.
#[allow(clippy::many_single_char_names)]
fn index_origin(win: &[Op], i: usize, ra: u8) -> Option<u32> {
    let (j, Op::Add(_, x, y)) = def_of(win, i, ra)? else { return None };
    [x, y].into_iter().find_map(|idx| {
        let (k, Op::Slli(_, src, 2)) = def_of(win, j, idx)? else { return None };
        let (m, Op::Load(_, off, a)) = def_of(win, k, src)? else { return None };
        u32::try_from(const_of(win, m, a)? + off).ok()
    })
}

fn indexed_at(win: &[Op], i: usize, site: u32, ra: u8, field: i64) -> Option<IndexedTable> {
    let (j, Op::Add(_, x, y)) = def_of(win, i, ra)? else { return None };
    [(x, y), (y, x)].into_iter().find_map(|(idx, b)| {
        let stride = stride_of(win, j, idx)?;
        let base = const_of(win, j, b).and_then(|v| u32::try_from(v).ok());
        Some(IndexedTable { site, base, stride, field })
    })
}

#[allow(clippy::many_single_char_names)]
fn jump_at(win: &[Op], i: usize, site: u32, r: u8) -> Option<JumpTable> {
    let (j, Op::Load(_, 0, ra)) = def_of(win, i, r)? else { return None };
    let t = indexed_at(win, j, site, ra, 0)?;
    let (k, Op::Add(_, x, y)) = def_of(win, j, ra)? else { return None };
    let idx = [x, y].into_iter().find(|r| matches!(def_of(win, k, *r), Some((_, Op::Slli(..)))))?;
    let (_, Op::Slli(_, src, 2)) = def_of(win, k, idx)? else { return None };
    let bound = (0..i).rev().take(LOOKBACK * 2).find_map(|p| match win.get(p) {
        Some(Op::GtuImm(a, v)) if *a == src => Some(*v),
        _ => None,
    })?;
    (t.stride == 4).then_some(JumpTable { site, base: t.base?, count: u32::try_from(bound + 1).ok()? })
}

/// One linear sweep of the image. `targets` are absolute addresses whose direct loads are to be listed.
#[must_use]
pub fn sweep(img: &AppImage<'_>, targets: &[u32]) -> Anchors {
    let mut out = Anchors::default();
    let mut win: Vec<Op> = Vec::new();
    let (mut off, bytes) = (0usize, img.slice(img.base(), img.len()).unwrap_or(&[]));
    while off < bytes.len() {
        let pc = img.base().wrapping_add(off as u32);
        let Ok((insn, len)) = bytes.get(off..).map_or(Err(()), |b| decode(Addr::new(pc), b).map_err(|_| ())) else {
            break;
        };
        off += len.max(1);
        if matches!(insn, Insn::Unknown { .. }) {
            continue;
        }
        let op = reduce(&insn);
        win.push(op);
        let i = win.len() - 1;
        match op {
            Op::Load(_, off2, a) => {
                if let Some(t) = indexed_at(&win, i, pc, a, off2) {
                    if let (4, Some(b), Some(src)) = (t.stride, t.base, index_origin(&win, i, a)) {
                        out.index_sources.push((pc, b, src));
                    }
                    out.indexed.push(t);
                }
                if let Some(base) = const_of(&win, i, a) {
                    let abs = (base + off2) as u32;
                    if targets.contains(&abs) {
                        out.abs_loads.push((pc, abs));
                    }
                }
            }
            Op::Store(v, off2, a) => {
                let abs = const_of(&win, i, a).and_then(|b| u32::try_from(b + off2).ok());
                if let Some(addr) = abs.filter(|x| targets.contains(x)) {
                    out.stores.push(StoreSite { site: pc, addr, value: const_of(&win, i, v) });
                }
            }
            Op::Jr(r) => out.jump_tables.extend(jump_at(&win, i, pc, r)),
            _ => {}
        }
        if win.len() > 4 * LOOKBACK {
            win.drain(..2 * LOOKBACK);
        }
    }
    out
}
