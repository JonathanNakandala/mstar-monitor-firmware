//! What a register holds, as far as the bytes alone say.

use std::collections::BTreeMap;

/// An abstract value.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Default)]
pub(crate) enum Val {
    /// This number.
    Const(u32),
    /// A fixed address plus an offset that is not known (an array index, a loop pointer).
    Near(u32),
    /// The stack pointer at entry plus this.
    Sp(i32),
    /// The value the register had at entry.
    Entry(u8),
    #[default]
    Unknown,
}

/// Lowest number taken for an address when something unknown is added to it.
const ADDRESS: u32 = 0x1_0000;

impl Val {
    /// The join of two paths.
    pub(crate) fn join(self, other: Self) -> Self {
        match (self, other) {
            _ if self == other => self,
            (Self::Const(a) | Self::Near(a), Self::Const(b) | Self::Near(b)) if a >= ADDRESS && b >= ADDRESS => {
                Self::Near(a.min(b))
            }
            _ => Self::Unknown,
        }
    }

    /// `self + n` for a known `n`.
    pub(crate) fn add(self, n: i32) -> Self {
        match self {
            Self::Const(a) => Self::Const(a.wrapping_add_signed(n)),
            Self::Sp(a) => Self::Sp(a.wrapping_add(n)),
            Self::Near(a) => Self::Near(a),
            Self::Entry(_) if n == 0 => self,
            _ => Self::Unknown,
        }
    }

    /// `self + other`.
    pub(crate) fn sum(self, other: Self) -> Self {
        match (self, other) {
            (Self::Const(n), v) | (v, Self::Const(n)) if matches!(v, Self::Sp(_) | Self::Const(_)) => {
                v.add(n.cast_signed())
            }
            (Self::Const(a) | Self::Near(a), _) | (_, Self::Const(a) | Self::Near(a)) if a >= ADDRESS => Self::Near(a),
            (Self::Const(0), v) | (v, Self::Const(0)) => v,
            _ => Self::Unknown,
        }
    }
}

/// Registers and the words saved on the stack (offset from the entry stack pointer).
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct State {
    pub(crate) regs: [Val; 32],
    pub(crate) slots: BTreeMap<i32, Val>,
}

impl State {
    /// The state at an entry: every register holds what it held, but r0 and the stack pointer.
    pub(crate) fn entry() -> Self {
        let mut regs = [Val::Unknown; 32];
        for (i, r) in regs.iter_mut().enumerate() {
            *r = Val::Entry(i as u8);
        }
        let mut s = Self { regs, slots: BTreeMap::new() };
        s.set(0, Val::Const(0));
        s.regs[1] = Val::Sp(0);
        s
    }

    pub(crate) fn get(&self, r: usize) -> Val {
        if r == 0 { Val::Const(0) } else { self.regs.get(r).copied().unwrap_or_default() }
    }

    pub(crate) fn set(&mut self, r: usize, v: Val) {
        if let Some(slot) = self.regs.get_mut(r) {
            *slot = if r == 0 { Val::Const(0) } else { v };
        }
    }

    /// Merges `other` into `self`; true if anything changed.
    pub(crate) fn join(&mut self, other: &Self) -> bool {
        let before = self.clone();
        for (a, b) in self.regs.iter_mut().zip(other.regs) {
            *a = a.join(b);
        }
        self.slots.retain(|k, v| {
            other.slots.get(k).is_some_and(|o| {
                *v = v.join(*o);
                true
            })
        });
        *self != before
    }
}
