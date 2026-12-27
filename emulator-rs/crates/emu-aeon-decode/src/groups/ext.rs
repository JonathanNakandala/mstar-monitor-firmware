//! Forms without a typed variant: the vendor name and the generic operand list.

use crate::operand::Operand;

/// A vendor form the typed groups do not model, kept with its generic operands so it still prints exactly and the
/// executor can match on [`ExtInsn::name`] when it adds semantics. [I: the reference emulator's decoder has no
/// semantics for these either.]
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ExtInsn {
    name: &'static str,
    len: usize,
    ops: Vec<Operand>,
}

impl ExtInsn {
    pub(crate) fn new(name: &'static str, len: usize, ops: Vec<Operand>) -> Self {
        Self { name, len, ops }
    }

    /// The full vendor name, for example `bg.divl` or `mv.add`.
    #[must_use]
    pub fn name(&self) -> &'static str {
        self.name
    }

    /// Length in bytes.
    #[must_use]
    pub fn len(&self) -> usize {
        self.len
    }

    /// Never true; present for the `len` convention.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        false
    }

    /// The printed operands.
    #[must_use]
    pub fn operands(&self) -> &[Operand] {
        &self.ops
    }
}
