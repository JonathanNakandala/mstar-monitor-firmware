//! Types of the symbolic handler walk: value labels, guards (branch decisions), path effects and the walk's inputs.

#![allow(clippy::many_single_char_names)]

use super::flat_ops::{Bin, Rel};
use super::image::AppImage;
use std::fmt;

/// What a symbolic value was loaded from.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Label {
    /// The UI state byte.
    State,
    /// The focus (row index) byte.
    Focus,
    /// A pointer word read from this absolute address (a struct pointer).
    Ptr(u32),
    /// A byte or halfword read at `off` from the struct the pointer at `ptr` names.
    Field {
        /// Address of the pointer word.
        ptr: u32,
        /// Offset of the byte in the struct.
        off: i64,
    },
    /// A memory cell at an absolute address.
    Mem(u32),
    /// A row field `+off` read through an address the walk could not resolve (the window row of the state record).
    Row(i64),
    /// The result of a call.
    Ret(u32),
    /// The event number the dispatcher was called with.
    Event,
    /// Another label masked with a constant.
    And(Box<Label>, i64),
    /// An expression the walk does not model, made at this address.
    Opaque(u32),
}

impl fmt::Display for Label {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::State => f.write_str("state"),
            Self::Event => f.write_str("event"),
            Self::Focus => f.write_str("focus"),
            Self::Ptr(a) => write!(f, "ptr[{a:#x}]"),
            Self::Field { ptr, off } => write!(f, "[{ptr:#x}]+{off:#x}"),
            Self::Mem(a) => write!(f, "mem[{a:#x}]"),
            Self::Row(o) => write!(f, "row+{o:#x}"),
            Self::Ret(a) => write!(f, "ret@{a:x}"),
            Self::And(l, m) => write!(f, "({l}&{m:#x})"),
            Self::Opaque(a) => write!(f, "expr@{a:x}"),
        }
    }
}

/// A register value.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Val {
    /// A constant.
    Const(i64),
    /// A labelled value plus a constant.
    Sym(Label, i64),
    /// Unknown.
    Unk,
}

/// One branch decision on the path: `label + add rel val` held (or did not).
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Guard {
    /// What is compared.
    pub label: Label,
    /// Constant added before the compare (byte wrapped for the state and focus).
    pub add: i64,
    /// Relation.
    pub rel: Rel,
    /// The constant compared with.
    pub val: i64,
    /// True when the relation held on this path.
    pub holds: bool,
}

impl Guard {
    /// Whether the guard holds for the concrete value `x` of its label (byte wrap applied).
    #[must_use]
    pub fn eval(&self, x: i64) -> bool {
        let wrap = |v: i64| if matches!(self.label, Label::State | Label::Focus) { v & 0xff } else { v };
        let (v, k) = (wrap(x + self.add), wrap(self.val));
        let r = match self.rel {
            Rel::Eq => v == k,
            Rel::Ne => v != k,
            Rel::Gtu => v > k,
            Rel::Leu => v <= k,
        };
        r == self.holds
    }
}

impl fmt::Display for Guard {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let op = match (self.rel, self.holds) {
            (Rel::Eq, true) | (Rel::Ne, false) => "==",
            (Rel::Ne, true) | (Rel::Eq, false) => "!=",
            (Rel::Gtu, true) | (Rel::Leu, false) => ">u",
            (Rel::Leu, true) | (Rel::Gtu, false) => "<=u",
        };
        let val = self.val;
        if self.add == 0 {
            write!(f, "{} {op} {val:#x}", self.label)
        } else {
            write!(f, "{}{:+#x} {op} {val:#x}", self.label, self.add)
        }
    }
}

/// What a path stored to the state or focus byte.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Target {
    /// A constant.
    Const(u8),
    /// A loaded value.
    Sym(Label),
}

/// How a path ended.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Effect {
    /// The state byte was written (and the focus byte, if the path wrote it before leaving).
    Goto {
        /// What was stored to the state byte (the last store on the path).
        state: Target,
        /// What was stored to the focus byte afterwards, if anything.
        focus: Option<Target>,
        /// Address of the state store.
        site: u32,
    },
    /// The path left without writing the state byte (returned, or went back to the loop head).
    NoChange,
    /// The path left after calling a function that itself writes the state byte (this call target): the state may differ.
    Via(u32),
    /// The step budget ended the path, or it left through an indirect jump.
    Cut,
}

/// One path through a handler.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Path {
    /// The branch decisions taken.
    pub guards: Vec<Guard>,
    /// How it ended.
    pub effect: Effect,
}

/// Where the walk looks for the state, and the dispatcher's loop head.
#[derive(Clone, Copy, Debug)]
pub struct Cfg<'a> {
    /// Address of the UI state byte.
    pub state: u32,
    /// Address of the focus byte.
    pub focus: u32,
    /// The dispatcher loop head: a jump here ends a path.
    pub head: u32,
    /// A concrete state and focus: loads of the two bytes then give constants and no guard on them is left open.
    pub known: Option<(u8, u8)>,
    /// Constant tables (the state records and their rows): loads from these ranges fold to the image's bytes.
    pub rom: Option<(AppImage<'a>, (u32, u32))>,
    /// Entry addresses of functions known to store to the state byte (sorted).
    pub writers: &'a [u32],
}

pub(super) fn val_of(v: &Val, add: i64) -> Val {
    match v {
        Val::Const(c) => Val::Const(c + add),
        Val::Sym(l, a) => Val::Sym(l.clone(), a + add),
        Val::Unk => Val::Unk,
    }
}

pub(super) fn contradicts(g: &[Guard], n: &Guard) -> bool {
    g.iter().any(|o| {
        o.label == n.label
            && o.add == n.add
            && o.rel == n.rel
            && ((o.val == n.val && o.holds != n.holds) || (o.rel == Rel::Eq && o.holds && n.holds && o.val != n.val))
    })
}

pub(super) fn fold(k: Bin, x: i64, y: i64) -> i64 {
    match k {
        Bin::Add => x + y,
        Bin::Sub => x - y,
        Bin::Mul => x * y,
        Bin::Shl => x << (y & 31),
        Bin::Shr => ((x as u64) >> (y & 31)) as i64,
    }
}

pub(super) fn opaque(at: u32) -> Val {
    Val::Sym(Label::Opaque(at), 0)
}

pub(super) fn load_abs(c: &Cfg<'_>, addr: u32, width: u8) -> Val {
    if let Some((st, fo)) = c.known {
        if addr == c.state {
            return Val::Const(i64::from(st));
        }
        if addr == c.focus {
            return Val::Const(i64::from(fo));
        }
    }
    let l = if addr == c.state {
        Label::State
    } else if addr == c.focus {
        Label::Focus
    } else if width == 4 {
        Label::Ptr(addr)
    } else {
        Label::Mem(addr)
    };
    Val::Sym(l, 0)
}

pub(super) fn rom_load(c: &Cfg<'_>, addr: u32, width: u8) -> Option<Val> {
    let (img, (lo, hi)) = c.rom?;
    if addr < lo || addr >= hi {
        return None;
    }
    let v = match width {
        1 => u32::from(img.u8(addr)?),
        2 => u32::from(img.u16(addr)?),
        _ => img.u32(addr)?,
    };
    Some(Val::Const(i64::from(v)))
}
