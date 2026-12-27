//! Hash-consed bit-vector terms in a per-thread arena. A [`Term`] is a copyable handle (the executor's `Word` trait
//! needs `Copy`); equal terms built twice are the same handle, so a shared sub-expression is printed once.

use std::cell::RefCell;
use std::collections::HashMap;

/// One node. Children are arena ids, always smaller than the node's own id.
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub enum Node {
    /// A constant (the width is stored beside the node).
    Const(u64),
    /// A free variable.
    Var(String),
    /// Unary operator (`bvnot`).
    Un(&'static str, u32),
    /// Binary operator whose result has the operand width (`bvadd`, `bvshl`, ...).
    Bin(&'static str, u32, u32),
    /// Comparison with a Bool result (`bvult`, `=`, ...); width 0 marks Bool.
    Cmp(&'static str, u32, u32),
    /// `ite` on a Bool child.
    Ite(u32, u32, u32),
    /// `zero_extend` or `sign_extend` by the number of bits, of a child.
    Ext(&'static str, u32, u32),
    /// `extract hi lo` of a child.
    Extract(u32, u32, u32),
}

#[derive(Default)]
struct Arena {
    nodes: Vec<(Node, u32)>,
    index: HashMap<(Node, u32), u32>,
}

thread_local! {
    static ARENA: RefCell<Arena> = RefCell::new(Arena::default());
}

fn mk(node: Node, width: u32) -> u32 {
    ARENA.with(|a| {
        let mut a = a.borrow_mut();
        if let Some(&id) = a.index.get(&(node.clone(), width)) {
            return id;
        }
        let id = a.nodes.len() as u32;
        a.nodes.push((node.clone(), width));
        a.index.insert((node, width), id);
        id
    })
}

/// The node and width of an arena id.
#[must_use]
pub fn node(id: u32) -> Option<(Node, u32)> {
    ARENA.with(|a| a.borrow().nodes.get(id as usize).cloned())
}

fn width_of(id: u32) -> u32 {
    node(id).map_or(0, |(_, w)| w)
}

/// A bit-vector term of a fixed width.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct Term(pub(crate) u32);

/// A one-bit term: the type of flags and comparison results (`Word::Bit`). It is a `(_ BitVec 1)`, like the flags.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct Bit(pub(crate) u32);

impl Term {
    /// A free variable of the given width.
    #[must_use]
    pub fn var(name: &str, width: u32) -> Self {
        Self(mk(Node::Var(name.to_string()), width))
    }

    /// A constant, truncated to `width` bits.
    #[must_use]
    pub fn constant(width: u32, v: u64) -> Self {
        let masked = if width >= 64 { v } else { v & ((1u64 << width) - 1) };
        Self(mk(Node::Const(masked), width))
    }

    /// Width in bits.
    #[must_use]
    pub fn width(self) -> u32 {
        width_of(self.0)
    }

    /// The arena id (stable for the thread; children have smaller ids).
    #[must_use]
    pub fn id(self) -> u32 {
        self.0
    }

    pub(crate) fn bin(op: &'static str, a: Self, b: Self) -> Self {
        Self(mk(Node::Bin(op, a.0, b.0), a.width()))
    }

    pub(crate) fn un(op: &'static str, a: Self) -> Self {
        Self(mk(Node::Un(op, a.0), a.width()))
    }

    /// Zero extension by `by` bits (`by == 0` is the identity).
    #[must_use]
    pub fn zext(self, by: u32) -> Self {
        if by == 0 { self } else { Self(mk(Node::Ext("zero_extend", by, self.0), self.width() + by)) }
    }

    /// Sign extension by `by` bits (`by == 0` is the identity).
    #[must_use]
    pub fn sext(self, by: u32) -> Self {
        if by == 0 { self } else { Self(mk(Node::Ext("sign_extend", by, self.0), self.width() + by)) }
    }

    /// Bits `hi..=lo` (SMT-LIB `extract`).
    #[must_use]
    pub fn extract(self, hi: u32, lo: u32) -> Self {
        Self(mk(Node::Extract(hi, lo, self.0), hi - lo + 1))
    }

    /// `(ite (op a b) #b1 #b0)` for a comparison operator.
    pub(crate) fn cmp(op: &'static str, a: Self, b: Self) -> Bit {
        let c = mk(Node::Cmp(op, a.0, b.0), 0);
        let (one, zero) = (Self::constant(1, 1), Self::constant(1, 0));
        Bit(mk(Node::Ite(c, one.0, zero.0), 1))
    }

    /// `(ite (= c #b1) a b)`: select between two words on a one-bit condition.
    pub(crate) fn pick(c: Bit, a: Self, b: Self) -> Self {
        let cond = mk(Node::Cmp("=", c.0, Self::constant(1, 1).0), 0);
        Self(mk(Node::Ite(cond, a.0, b.0), a.width()))
    }

    /// The same value read as an `(_ BitVec 1)` flag; the width must be 1.
    #[must_use]
    pub fn as_bit(self) -> Bit {
        Bit(self.0)
    }
}

impl Bit {
    /// A free one-bit variable (a flag: `CY`, `F`, `OV`).
    #[must_use]
    pub fn var(name: &str) -> Self {
        Self(Term::var(name, 1).0)
    }

    /// The flag as a width-1 term.
    #[must_use]
    pub fn term(self) -> Term {
        Term(self.0)
    }
}
