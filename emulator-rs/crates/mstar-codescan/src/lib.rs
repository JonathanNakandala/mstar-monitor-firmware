//! Finds code in an unpacked AEON application that nothing else is known about: where code lies, where functions start,
//! who calls whom, which addresses the code builds, and whether the load address fits.
//!
//! Everything is an offset into the application, except the values that code builds, which are run-time addresses.
//! Calls are relative to the program counter in this instruction set, so following them needs no load address. The addresses
//! that the code builds are absolute; [`check_base`] compares them with the places of the texts for every load address.
//!
//! Closed spans are barriers: nothing in them is decoded, followed, searched or reported. That code goes into one is noted,
//! so that a report can say how many calls it leaves out.
#![forbid(unsafe_code)]

mod fit;
mod found;
mod interrupts;
mod pointers;
mod program;
mod state;
mod texts;
mod walk;

pub use fit::{Fit, check as check_base};
pub use found::{Call, Ref, RefKind, Start, StartKind};
pub use interrupts::{Candidate, Interrupts, Role, StartUp, find_interrupts};
pub use pointers::Pointer;
pub use program::Program;
pub use texts::{MIN_TEXT, Text, texts};

use walk::Walk;

/// A stretch of the application that holds code.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Area {
    /// First byte.
    pub start: usize,
    /// One past the last byte.
    pub end: usize,
    /// Bytes of it that following the code reached.
    pub reached: usize,
}

/// What was found. Lists are sorted by offset.
#[derive(Clone, Debug, Default)]
pub struct Scan {
    /// Where code lies.
    pub areas: Vec<Area>,
    /// Function starts.
    pub starts: Vec<Start>,
    /// Calls between reached code and any place in the application.
    pub calls: Vec<Call>,
    /// Calls to an address outside the application.
    pub calls_outside: usize,
    /// Calls, jumps and branches of reached code into a closed span. They are in no other list.
    pub calls_closed: Vec<Call>,
    /// Addresses the code builds or uses.
    pub refs: Vec<Ref>,
    /// Words in the data that hold the address of a text or a function.
    pub pointers: Vec<Pointer>,
    /// Texts (ASCII, ended by a zero byte).
    pub texts: Vec<Text>,
    /// The load-address check.
    pub fit: Fit,
}

/// Scans `app`, loaded at `base`. `closed` are the `[start, end)` spans that must stay closed.
#[must_use]
pub fn scan(app: &[u8], base: u32, closed: &[(usize, usize)]) -> Scan {
    let program = Program::new(app, closed);
    let mut walk = Walk::new(&program);
    walk.seed_from_calls();
    let mut texts = texts(&program);
    texts.retain(|t| !walk.reached_any(t.start, t.end));
    let fit = check_base(&walk.refs, &texts, base);
    // Starts without a stack set-up are only believed when nothing surer is left: many such places are cases of a `switch`.
    while pointers::follow(&mut walk, base, true)
        || walk.fill_gaps(true)
        || pointers::follow(&mut walk, base, false)
        || walk.fill_gaps(false)
        || walk.split_at_jumps()
    {}
    texts.retain(|t| !walk.reached_any(t.start, t.end));
    let pointers = pointers::list(&walk, base, &texts);
    walk.finish(texts, pointers, fit)
}
