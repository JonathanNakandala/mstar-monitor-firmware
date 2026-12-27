//! Finds the timer interrupt handler and the word it counts in, from how the processor and such firmware behave. No
//! address, name or hash of any monitor is used.
//!
//! The processor starts an exception at a fixed place, `0x100 * number` bytes into the start-up code: 5 is the timer and
//! 8 a hardware source. The stub there saves the registers and hands over to a routine of the application. That routine
//! is the handler the emulator calls. Usually it is a dispatcher: it reads which source asks (SPR 0x4802) and calls the
//! entry of a table. Entry 0 is the timer's own function, which counts the clock word.
//!
//! Everything here reads code along straight lines only, so a firmware that does things another way gets no answer or a
//! "possible" one, never a guessed "likely".

mod linear;
mod routes;
mod vectors;
mod words;

use crate::Scan;
use crate::program::Program;

/// SPR that says which interrupt sources are pending.
pub(crate) const PIC_STATUS: u32 = 0x4802;
/// SPR that sets up the timer.
pub(crate) const TIMER_MODE: u32 = 0x5000;
/// Exception number of the timer.
pub(crate) const TIMER_VECTOR: usize = 5;
/// Exception number of a hardware source.
pub(crate) const SOURCE_VECTOR: usize = 8;

/// The start-up code in front of the application, where the exception entries are.
#[derive(Clone, Copy, Debug)]
pub struct StartUp<'a> {
    /// Its bytes, closed parts blanked.
    pub code: &'a [u8],
    /// Run-time address of its first byte (entry 0).
    pub base: u32,
}

/// What a candidate is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Role {
    /// The routine the exception entry hands over to.
    Entry,
    /// The timer function that the dispatcher calls.
    TimerFunction,
}

/// One candidate for `interrupt.handler`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Candidate {
    /// Run-time address.
    pub address: u32,
    /// What it is.
    pub role: Role,
    /// True only if every link of the chain was found and nothing speaks against it.
    pub likely: bool,
    /// The word this handler (or the timer function it calls) counts in.
    pub tick_word: Option<u32>,
    /// What was seen, in plain words.
    pub evidence: Vec<String>,
}

/// What was found, the best first.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Interrupts {
    /// Candidates for the handler.
    pub candidates: Vec<Candidate>,
    /// Things a reader should know, in plain words.
    pub notes: Vec<String>,
}

/// The application with what the code scan found in it.
pub(crate) struct App<'a> {
    pub(crate) program: Program<'a>,
    pub(crate) base: u32,
    pub(crate) scan: &'a Scan,
}

impl App<'_> {
    /// The offset of a run-time address, if code can be read there.
    pub(crate) fn offset(&self, address: u32) -> Option<usize> {
        let at = address.checked_sub(self.base)? as usize;
        self.program.insn(at).map(|_| at)
    }

    pub(crate) fn address(&self, at: usize) -> u32 {
        self.base.wrapping_add(at as u32)
    }

    /// The start of the function that holds offset `at`.
    pub(crate) fn owner(&self, at: usize) -> Option<usize> {
        let i = self.scan.starts.partition_point(|s| s.at <= at);
        self.scan.starts.get(i.checked_sub(1)?).map(|s| s.at)
    }
}

/// Looks for the handler and the tick word. `scan` is the result of [`crate::scan`] for the same bytes.
#[must_use]
pub fn find_interrupts(app: &[u8], base: u32, closed: &[(usize, usize)], scan: &Scan, start_up: StartUp) -> Interrupts {
    let app = App { program: Program::new(app, closed), base, scan };
    routes::search(&app, start_up)
}
