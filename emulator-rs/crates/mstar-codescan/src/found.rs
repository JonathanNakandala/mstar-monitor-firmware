//! What the search reports.

/// How a function start was found, the surest first.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum StartKind {
    /// Reached code calls it.
    Called,
    /// The data or the code holds its address.
    Pointer,
    /// It lies behind the end of other code and reads as a function; nothing found refers to it.
    Guess,
}

/// The start of a function.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Start {
    /// Offset of its first instruction.
    pub at: usize,
    /// Offset behind the last instruction that was reached before the next start.
    pub end: usize,
    /// How it was found.
    pub kind: StartKind,
    /// True if it begins by making room on the stack.
    pub stack: bool,
}

/// A call or a jump from one function to the start of another.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Call {
    /// Offset of the instruction.
    pub from: usize,
    /// Offset of the called function.
    pub to: usize,
    /// True for a plain jump (a function that ends by handing over to another).
    pub jump: bool,
}

/// What the code does with an address.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum RefKind {
    /// Puts it into a register.
    Built,
    /// Reads from it.
    Read,
    /// Writes to it.
    Write,
}

/// An address used by an instruction.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Ref {
    /// Offset of the instruction that completes the address.
    pub at: usize,
    /// The run-time address.
    pub value: u32,
    /// What happens with it.
    pub kind: RefKind,
}
