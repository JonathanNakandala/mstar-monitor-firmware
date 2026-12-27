//! The test of a loaded value and the branch that acts on it.

use emu_aeon_decode::Cond;

/// One test of the loaded value: `((value & mask) >> shift) cond imm`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Test {
    /// Bits of the value that take part.
    pub mask: u32,
    /// Right shift applied after the mask.
    pub shift: u32,
    /// Bits the masked value is sign extended from (0: not extended; 8 or 16 after `extbs`, `exths`, `lbs`, `lhs`).
    pub sext: u32,
    /// Comparison.
    pub cond: Cond,
    /// Constant it is compared against.
    pub imm: i32,
}

/// The branch that acts on a [`Test`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct BranchUse {
    /// The test the branch acts on.
    pub test: Test,
    /// Address of the branch.
    pub at: u32,
    /// Its target.
    pub target: u32,
    /// True if the branch is taken when the test holds.
    pub taken_when_true: bool,
    /// The target is at or before the load (the branch closes a loop over the read).
    pub back_edge: bool,
    /// The fall-through path jumps back to at or before the load within a few instructions.
    pub fall_back_jump: Option<u32>,
}

/// What the code after a load does with the value.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Use {
    /// Every test of the value seen before the first branch, in order.
    pub tests: Vec<Test>,
    /// The branch that follows the tests, if any.
    pub branch: Option<BranchUse>,
    /// The value (or a masked copy) is stored.
    pub stored: bool,
    /// The value is passed on in an argument register to a call, or used in arithmetic.
    pub used: bool,
}

/// True if `value` satisfies the test (the value is first limited to the width the test saw).
#[must_use]
pub fn holds(t: &Test, value: u32) -> bool {
    let mut eff = (value & t.mask) >> t.shift;
    if (1..32).contains(&t.sext) && t.shift == 0 {
        eff = (((eff << (32 - t.sext)) as i32) >> (32 - t.sext)) as u32;
    }
    let k = t.imm as u32;
    match t.cond {
        Cond::Eq => eff == k,
        Cond::Ne => eff != k,
        Cond::Les => (eff as i32) <= t.imm,
        Cond::Leu => eff <= k,
        Cond::Gts => (eff as i32) > t.imm,
        Cond::Gtu => eff > k,
    }
}
