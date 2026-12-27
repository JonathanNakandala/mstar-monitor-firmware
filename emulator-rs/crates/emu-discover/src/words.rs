//! The summary in plain sentences, and the same as JSON. A sentence says no more than the run or the board file shows.

use crate::session::Report;
use crate::summary::{MainLoop, Place, Step, Stop, Summary};
use serde_json::{Value, json};

/// Boards named in the "who else" line.
const BOARDS_NAMED: usize = 5;

/// A count with thousands separators.
#[must_use]
pub fn number(n: u64) -> String {
    let digits = n.to_string();
    let mut out = String::new();
    for (i, c) in digits.chars().enumerate() {
        if i > 0 && (digits.len() - i).is_multiple_of(3) {
            out.push(',');
        }
        out.push(c);
    }
    out
}

fn how_far(r: &Report, place: Place) -> String {
    let guess = if r.facts.guessed { " That address is a guess in the board file: check it." } else { "" };
    let last = r.facts.entered.last().filter(|e| e.0 != "stage1");
    let after = last.map_or_else(String::new, |e| format!("{:#x} after {} instructions", e.1, number(e.2)));
    match place {
        Place::Main => {
            let (at, n) = r.facts.entered.iter().find(|e| e.0 == "app").map_or((0, 0), |e| (e.1, e.2));
            format!("the main program. It was entered at {at:#x} after {} instructions.{guess}", number(n))
        }
        Place::StartUp => "the start-up code only, its first part. The main program was not reached.".to_owned(),
        Place::LateStartUp => format!(
            "the start-up code only, its second part, entered at {after}.{guess} The main program was not reached."
        ),
        Place::Unknown => format!(
            "{} instructions. The board file does not say where the main program starts, so this cannot tell whether it was reached.",
            number(r.run.icount)
        ),
    }
}

fn why(r: &Report, stop: &Stop, main_loop: &MainLoop) -> String {
    let blocks = match r.run.tail.distinct_blocks {
        1 => "one piece of code".to_owned(),
        n => format!("{n} pieces of code"),
    };
    let budget = number(r.run.icount);
    match stop {
        Stop::Closed { address } => format!(
            "the code uses register {address:#010x}, which is on the project's list of closed registers. The run ends here on purpose."
        ),
        Stop::Waiting { address, pc, reads, ended: true, .. }
            if matches!(main_loop, MainLoop::Named { going: true, .. }) =>
        {
            format!(
                "register {address:#010x} was read {} times at {pc:#x}, the limit for one register. The main loop was still going round, so this need not be a wait.",
                number(*reads)
            )
        }
        Stop::Waiting { address, pc, reads, ended: true, tested: false, .. } => format!(
            "the code at {pc:#x} reads register {address:#010x} over and over, probably waiting for it to change. Read {} times.",
            number(*reads)
        ),
        Stop::Waiting { address, pc, reads, ended: true, .. } => {
            format!("the code at {pc:#x} waits for register {address:#010x} to change. Read {} times.", number(*reads))
        }
        Stop::Waiting { address, pc, reads, .. } => format!(
            "{budget} instructions, the limit, were used up while the code went round in {blocks}. It kept reading register {address:#010x} at {pc:#x} ({} times lately), so it probably waits for it.",
            number(*reads)
        ),
        Stop::Silent { quiet } => format!(
            "{budget} instructions, the limit, were used up while the code went round in {blocks}, last at {:#x}. For {} instructions it touched no register, so it does not wait for one.{}",
            r.run.pc,
            number(*quiet),
            if r.facts.ticks {
                ""
            } else {
                " The board file names no interrupt handler, so the emulator sends no timer ticks: a wait for the timer cannot end. `mstarfw code interrupts FILE` looks for one."
            }
        ),
        Stop::Crash(text) => {
            format!("the program could not go on: {}.", text.strip_prefix("stopped: ").unwrap_or(text))
        }
        Stop::Budget => format!("{budget} instructions, the limit, were used up. The program was still running."),
    }
}

fn main_loop(r: &Report, m: &MainLoop) -> String {
    match m {
        MainLoop::Named { seen, going } => format!(
            "reached. The run came {} time(s) to {:#x}, the address the board file names{}.",
            number(seen.rounds),
            seen.head,
            if *going { ", and was still going round at the end" } else { ", but it was not going round at the end" }
        ),
        MainLoop::Likely(s) => format!(
            "perhaps the loop at {:#x}. It is in the main program, went round {} times and was still running at the end. Not confirmed.",
            s.head,
            number(s.rounds)
        ),
        MainLoop::NotFound { start_up, left } => {
            let named = r.facts.main_loop.map_or("not found.".to_owned(), |a| {
                format!("not reached. The board file names {a:#x}; the run did not come there.")
            });
            let more = match (start_up, left) {
                (0, 0) => "",
                (_, 0) => " The loops in the details are inside the start-up code.",
                (0, _) => " The loops in the details are in the main program, but had ended before the run did.",
                _ => " The loops in the details are in the start-up code or had ended before the run did.",
            };
            format!("{named}{more}")
        }
    }
}

fn next(s: &Step) -> String {
    match s {
        Step::Again { why, longer, .. } => format!(
            "{why}.{} It also adds the proposals that need no review to the overlay file.",
            if *longer { " It can take ten times as long as this run." } else { "" }
        ),
        Step::Take { id, from } => format!(
            "proposal {id} gives this register an answer{}. Not confirmed: look at it with --verbose first. This adds it:",
            from.as_ref().map_or_else(|| " derived from the code".to_owned(), |b| format!(" borrowed from {b}"))
        ),
        Step::Run => "the main loop runs, so try a normal run with this board file:".to_owned(),
        Step::Person(what) => {
            format!("no command leads on from here. A person has to {what}. See docs/tools/add-monitor.md.")
        }
        Step::Nothing => "nothing. This register stays closed on purpose.".to_owned(),
    }
}

/// Registers the run read without a confirmed answer.
fn unconfirmed(r: &Report) -> usize {
    r.run.reads.iter().filter(|u| !u.row_exists).count() + r.facts.overlay_reads
}

/// The lines `(label, sentence)`.
fn lines(r: &Report, s: &Summary) -> Vec<(&'static str, String)> {
    let mut out = Vec::new();
    if let Some(m) = &r.facts.mismatch {
        out.push(("Careful", format!("the file does not match the board file ({m}). What follows may mean nothing.")));
    }
    out.push(("How far", how_far(r, s.place)));
    out.push(("Why it stopped", why(r, &s.stop, &s.main_loop)));
    if let Stop::Waiting { read_by, .. } = &s.stop {
        let names = read_by.iter().take(BOARDS_NAMED).map(String::as_str).collect::<Vec<_>>().join(", ");
        out.push((
            "Who else reads it",
            match read_by.len() {
                0 => "none of the boards consulted.".to_owned(),
                n if n > BOARDS_NAMED => format!("{names} and {} more.", n - BOARDS_NAMED),
                _ => format!("{names}."),
            },
        ));
    }
    out.push(("Main loop", main_loop(r, &s.main_loop)));
    let n = unconfirmed(r);
    if n > 0 {
        out.push(("How sure", format!("{n} registers that the board's own table does not list gave 0, the last value written, or a proposed answer. A wrong answer can send the program the wrong way.")));
    }
    out.push(("Next", next(&s.step)));
    out
}

/// The summary as text; `command` is the command line of the next step, if there is one.
#[must_use]
pub fn summary_text(r: &Report, s: &Summary, command: Option<&str>) -> String {
    let mut out = String::new();
    for (label, text) in lines(r, s) {
        out.push_str(&format!("{label}: {text}\n"));
    }
    if let Some(c) = command {
        out.push_str(&format!("  {c}\n"));
    }
    out
}

/// The summary as JSON (the `summary` field of the proposal file).
#[must_use]
pub fn summary_json(r: &Report, s: &Summary, command: Option<&str>) -> Value {
    let reached = match s.place {
        Place::StartUp | Place::LateStartUp => "start-up code",
        Place::Main => "main program",
        Place::Unknown => "unknown",
    };
    let hex = |a: u32| format!("{a:#010x}");
    let stop = match &s.stop {
        Stop::Closed { address } => json!({"kind": "closed-register", "address": hex(*address)}),
        Stop::Waiting { address, pc, reads, ended, tested, read_by } => {
            json!({"kind": "waiting", "address": hex(*address), "pc": format!("{pc:#x}"), "reads": reads, "run_ended_for_it": ended, "loop_test_recognised": tested, "read_by": read_by})
        }
        Stop::Silent { quiet } => json!({"kind": "loop-without-register", "instructions_since_register_access": quiet}),
        Stop::Crash(text) => json!({"kind": "crash", "error": text}),
        Stop::Budget => json!({"kind": "budget"}),
    };
    let main = match &s.main_loop {
        MainLoop::Named { seen, going } => {
            json!({"state": if *going { "reached" } else { "reached-and-left" }, "address": format!("{:#x}", seen.head), "rounds": seen.rounds})
        }
        MainLoop::Likely(l) => {
            json!({"state": "not-confirmed", "address": format!("{:#x}", l.head), "rounds": l.rounds})
        }
        MainLoop::NotFound { .. } => json!({"state": "not-found", "address": null, "rounds": 0}),
    };
    let text: serde_json::Map<String, Value> =
        lines(r, s).into_iter().map(|(label, text)| (label.to_lowercase().replace(' ', "_"), json!(text))).collect();
    json!({"reached": reached, "stop": stop, "main_loop": main, "unconfirmed_answers": unconfirmed(r), "matches_board": r.facts.mismatch.is_none(), "next_command": command, "text": text})
}
