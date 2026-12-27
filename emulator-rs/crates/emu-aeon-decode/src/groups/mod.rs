//! One file per instruction group: its enum, its decode function (typed operands from the generic operand list) and
//! its printing. Adding an instruction to a group touches that group's file only.

mod alu;
mod branch;
mod cache;
mod cmp;
mod ext;
mod mem;
mod spr;
mod sys;

pub use alu::{AluImmOp, AluInsn, AluOp, AluRiOp, AluRrOp, Src};
pub use branch::{BranchInsn, Cond};
pub use cache::{CacheInsn, CacheOp, LineOp};
pub use cmp::{CmpInsn, FIXED_IMMEDIATE};
pub use ext::ExtInsn;
pub use mem::MemInsn;
pub use spr::SprInsn;
pub use sys::{SysInsn, SysOp};

use crate::insn::{Enc, Insn};
use crate::operand::Operand;

/// The core groups, in the order the decoder tries them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Group {
    Alu,
    Cmp,
    Mem,
    Branch,
    Spr,
    Sys,
    Cache,
}

const ORDER: [Group; 7] = [Group::Alu, Group::Cmp, Group::Mem, Group::Branch, Group::Spr, Group::Sys, Group::Cache];

/// The encoding and the base mnemonic of a vendor name. The eight 32-bit `bn.*` double-float forms are not core forms,
/// so the prefix must agree with the length.
pub(crate) fn split(name: &'static str, len: usize) -> (Option<Enc>, &'static str) {
    let (prefix, base) = name.split_once('.').unwrap_or(("", name));
    (Enc::from_prefix(prefix).filter(|e| e.bytes() == len), base)
}

fn try_group(g: Group, enc: Enc, base: &str, ops: &[Operand]) -> Option<Insn> {
    match g {
        Group::Alu => alu::decode(enc, base, ops).map(Insn::Alu),
        Group::Cmp => cmp::decode(enc, base, ops).map(Insn::Cmp),
        Group::Mem => mem::decode(enc, base, ops).map(Insn::Mem),
        Group::Branch => branch::decode(enc, base, ops).map(Insn::Branch),
        Group::Spr => spr::decode(enc, base, ops).map(Insn::Spr),
        Group::Sys => sys::decode(enc, base, ops).map(Insn::Sys),
        Group::Cache => cache::decode(enc, base, ops).map(Insn::Cache),
    }
}

fn chain(enc: Enc, base: &str, ops: &[Operand]) -> Option<Insn> {
    ORDER.iter().find_map(|g| try_group(*g, enc, base, ops))
}

/// Builds the typed instruction for a matched form, or the generic [`Insn::Ext`]. Tries every group in order: the
/// reference for [`classify_hinted`].
#[cfg(test)]
pub(crate) fn classify(name: &'static str, len: usize, ops: &[Operand]) -> Insn {
    let (enc, base) = split(name, len);
    enc.and_then(|e| chain(e, base, ops)).unwrap_or_else(|| Insn::Ext(ExtInsn::new(name, len, ops.to_vec())))
}

/// The first group that takes a form, found once per form with zero operands of the form's types. Which group takes
/// a form depends on its name and operand types only, except that `spr` also refuses an out-of-range number.
pub(crate) fn probe(name: &'static str, len: usize, dummy: &[Operand]) -> Option<Group> {
    let (enc, base) = split(name, len);
    let enc = enc?;
    ORDER.iter().copied().find(|g| try_group(*g, enc, base, dummy).is_some())
}

/// [`classify`] with the form's group known: only that group is tried, and the whole chain only if it refuses these
/// operand values. A form no group takes is `Ext` without trying any.
pub(crate) fn classify_hinted(
    name: &'static str,
    len: usize,
    place: (Option<Enc>, &str, Option<Group>),
    ops: &[Operand],
) -> Insn {
    let (enc, base, group) = place;
    if let (Some(enc), Some(g)) = (enc, group)
        && let Some(insn) = try_group(g, enc, base, ops).or_else(|| chain(enc, base, ops))
    {
        return insn;
    }
    Insn::Ext(ExtInsn::new(name, len, ops.to_vec()))
}
