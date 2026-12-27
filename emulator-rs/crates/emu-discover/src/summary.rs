//! What a run means, as data: how far it came, why it stopped, whether a main loop was seen, and the one step that can help
//! next. Every field comes from the run or the board file; `words` puts it into sentences.

use crate::closed::is_closed;
use crate::model::{Model, Proposal};
use crate::run::End;
use crate::session::{Report, next_poll_stop};
use crate::tail::State;
use crate::{Config, LoopSeen};
use emu_core::EmuError;

/// How far the run came.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Place {
    /// Only the first part of the start-up code.
    StartUp,
    /// The second part of the start-up code, or the short code before the main program.
    LateStartUp,
    /// The address the board file gives for the start of the main program.
    Main,
    /// The board file does not say where the main program starts.
    Unknown,
}

/// Why the run ended.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Stop {
    /// At a register that stays closed on purpose.
    Closed {
        /// The register.
        address: u32,
    },
    /// The code reads one register again and again.
    Waiting {
        /// The register.
        address: u32,
        /// Where the code reads it.
        pc: u32,
        /// Reads there.
        reads: u64,
        /// True: the run was ended for it. False: the budget ended while the code went round.
        ended: bool,
        /// A test of the value that decides whether the loop goes on was recognised.
        tested: bool,
        /// Known boards whose tables have the register too.
        read_by: Vec<String>,
    },
    /// The code goes round without touching a register; `quiet` instructions since the last access.
    Silent {
        /// Instructions since the last register access.
        quiet: u64,
    },
    /// The emulated program could not go on.
    Crash(String),
    /// The budget was used up while the program went on through its code.
    Budget,
}

/// What is known about the main loop.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum MainLoop {
    /// The run came to the address the board file names; `going` if it was still coming back to it at the end.
    Named {
        /// Address and counts.
        seen: LoopSeen,
        /// Still going round at the end.
        going: bool,
    },
    /// A loop in the main program that was still going round at the end. Not confirmed.
    Likely(LoopSeen),
    /// None. Loops of the main program the run left again.
    NotFound {
        /// Loop candidates found in the start-up code.
        start_up: usize,
        /// Loop candidates of the main program that were not running at the end.
        left: usize,
    },
}

/// The one step that can help.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Step {
    /// The same run again with these limits, `--apply safe --rounds N`.
    Again {
        /// `--steps`.
        steps: u64,
        /// `--poll-stop`.
        poll_stop: u64,
        /// What it changes.
        why: &'static str,
        /// The budget grows.
        longer: bool,
    },
    /// Take over one proposal a person has looked at.
    Take {
        /// Its id.
        id: String,
        /// The board whose answer it is, if it is borrowed.
        from: Option<String>,
    },
    /// Run it normally: the board file is complete enough.
    Run,
    /// A person has to read code or fill in the board file.
    Person(&'static str),
    /// Nothing: the stop is on purpose.
    Nothing,
}

/// The limits of the run and what was taken over after it.
#[derive(Clone, Copy, Debug)]
pub struct Limits {
    /// The budget and the poll limit of the run.
    pub cfg: Config,
    /// The largest poll limit.
    pub poll_stop_max: u64,
    /// Rows added to the overlay after this run (the run did not have them yet).
    pub added: usize,
}

/// The whole.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Summary {
    /// How far.
    pub place: Place,
    /// Why it ended.
    pub stop: Stop,
    /// The main loop.
    pub main_loop: MainLoop,
    /// What next.
    pub step: Step,
}

/// A budget this large is not raised further.
const STEPS_MAX: u64 = 1_000_000_000;
/// A loop without register access may be a long copy; after this many instructions it is taken for a wait.
const QUIET_SURE: u64 = 100_000_000;
/// Factor by which a budget grows.
const GROWTH: u64 = 10;

/// Judges the run.
#[must_use]
pub fn summarize(r: &Report, limits: &Limits) -> Summary {
    let place = place(r);
    let main_loop = main_loop(r, place);
    let stop = stop(r, &main_loop);
    let step = step(r, limits, place, &stop, &main_loop);
    Summary { place, stop, main_loop, step }
}

fn place(r: &Report) -> Place {
    let has = |n: &str| r.facts.entered.iter().any(|e| e.0 == n);
    if has("app") {
        Place::Main
    } else if r.facts.main_entry.is_none() {
        Place::Unknown
    } else if has("stage2") || has("prefix") {
        Place::LateStartUp
    } else {
        Place::StartUp
    }
}

fn main_loop(r: &Report, place: Place) -> MainLoop {
    let insns = r.run.flow.insns;
    let ended = r.run.end == End::Budget;
    if let Some(seen) = r.run.main_loop {
        return MainLoop::Named { seen, going: seen.still_running(insns) };
    }
    // The candidates come best first; several can belong to one loop.
    let mut heads: Vec<LoopSeen> = Vec::new();
    for s in r.candidates.iter().filter_map(|c| c.seen) {
        if !heads.iter().any(|h| h.head == s.head) {
            heads.push(s);
        }
    }
    let from = r.run.flow.main_from.filter(|_| place == Place::Main);
    let (own, start_up): (Vec<_>, Vec<_>) = heads.into_iter().partition(|s| from.is_some_and(|f| s.first >= f));
    // A board that names its main loop is not told another one.
    if ended && r.facts.main_loop.is_none() {
        if let Some(s) = own.iter().find(|s| s.still_running(insns)) {
            return MainLoop::Likely(*s);
        }
    }
    MainLoop::NotFound { start_up: start_up.len(), left: own.len() }
}

fn stop(r: &Report, main_loop: &MainLoop) -> Stop {
    if let (End::Budget, true) = (&r.run.end, going(main_loop)) {
        return Stop::Budget;
    }
    if let Some(w) = r.run.waited() {
        if is_closed(&r.board, w.address) {
            return Stop::Closed { address: w.address };
        }
        let read = r.run.reads.iter().find(|u| u.address == w.address && u.pc == w.pc);
        let tested = read.and_then(|u| u.usage.branch).is_some_and(|b| b.back_edge || b.fall_back_jump.is_some());
        let read_by = r.readers.iter().filter(|(a, _)| *a == w.address).map(|(_, b)| b.clone()).collect();
        return Stop::Waiting { address: w.address, pc: w.pc, reads: w.reads, ended: w.ended, tested, read_by };
    }
    match (&r.run.end, &r.run.error) {
        (End::Error(_), Some(EmuError::BusHang(a) | EmuError::UnknownRegister(a))) if is_closed(&r.board, a.get()) => {
            Stop::Closed { address: a.get() }
        }
        (End::Error(text), _) => Stop::Crash(text.clone()),
        _ if r.run.tail.state == State::Parked => {
            Stop::Silent { quiet: r.run.icount - r.run.tail.last_bus.unwrap_or(0) }
        }
        _ => Stop::Budget,
    }
}

fn going(m: &MainLoop) -> bool {
    matches!(m, MainLoop::Likely(_) | MainLoop::Named { going: true, .. })
}

fn step(r: &Report, l: &Limits, place: Place, stop: &Stop, main_loop: &MainLoop) -> Step {
    let (steps, poll) = (l.cfg.steps, l.cfg.poll_stop);
    let again = |n: u64, poll_stop, why| Step::Again { steps: n, poll_stop, why, longer: n > steps };
    if l.added > 0 && !matches!(stop, Stop::Closed { .. }) {
        return again(steps, poll, "run it again. The answers just added were not used yet");
    }
    if let (MainLoop::Named { going: true, .. }, false) = (main_loop, matches!(stop, Stop::Closed { .. })) {
        return if r.facts.guessed {
            Step::Person(
                "check the answers in the overlay one by one and move the right ones into the board's own table",
            )
        } else {
            Step::Run
        };
    }
    let longer = || (steps < STEPS_MAX).then(|| steps.saturating_mul(GROWTH).min(STEPS_MAX));
    match stop {
        Stop::Closed { .. } => Step::Nothing,
        Stop::Waiting { address, ended, .. } => {
            // An answer that is in use already and did not end the wait is not offered again.
            let used = r.facts.answered.contains(address);
            let answer =
                r.proposals.iter().find(|p| p.address == *address && p.model != Model::Latch && !p.closed && !used);
            if answer.is_some_and(|p| !p.needs_review) {
                return again(
                    steps,
                    poll,
                    "run it again and give this register the answer that the loop itself tests for",
                );
            }
            if let Some(n) = next_poll_stop(r, &l.cfg, l.poll_stop_max) {
                return again(
                    steps,
                    n,
                    "run it again and wait longer. Some waits end by themselves after enough reads, others never do",
                );
            }
            if let (false, Some(n)) = (*ended, longer()) {
                return again(
                    n,
                    poll,
                    "let it run longer. Some waits end by themselves after enough reads, others never do",
                );
            }
            answer.map_or(Step::Person("read the code at that address and find the value that ends the wait"), take)
        }
        Stop::Silent { quiet } => match longer() {
            Some(n) if *quiet < QUIET_SURE => {
                again(n, poll, "let it run longer. A long copy or unpacking looks the same as a wait without end")
            }
            _ if !r.facts.ticks => Step::Person(
                "read the code at the last address. If it waits for the timer, the board file needs the interrupt handler and the tick counter (interrupt.handler, interrupt.tick_word): `mstarfw code interrupts FILE` looks for both",
            ),
            _ => Step::Person("read the code at the last address and find what it waits for in memory"),
        },
        Stop::Crash(_) => Step::Person(
            "read the code before that address: find which register answer or which start address in the board file led there",
        ),
        Stop::Budget => match main_loop {
            MainLoop::Likely(_) => Step::Person(
                "read the code of that loop. If it handles buttons, timers and signals in turn, enter its address in the board file as hooks.main_loop",
            ),
            _ => longer().map_or(
                Step::Person("read the code the run ended in: more instructions alone did not lead on"),
                |n| {
                    again(
                        n,
                        poll,
                        if place == Place::Main {
                            "let it run longer, to see whether a main loop follows"
                        } else {
                            "let it run longer. The program was still going through its code"
                        },
                    )
                },
            ),
        },
    }
}

fn take(p: &Proposal) -> Step {
    Step::Take { id: p.id.clone(), from: p.source.strip_prefix("borrowed:").map(str::to_owned) }
}
