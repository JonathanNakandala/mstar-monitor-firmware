//! One discovery pass: build the learn-mode machine on the board's table plus the overlay, run it, classify, propose.

use crate::borrow::{self, Known};
use crate::classify::propose;
use crate::closed::{blank, is_closed, seal};
use crate::hooks::{Candidate, candidates};
use crate::model::Proposal;
use crate::overlay::Overlay;
use crate::run::{Config, End, Run, run};
use emu_bus::{Kind, StrictTable};
use emu_core::EmuResult;
use emu_machine::{Board, Machine, Phase, Status};

/// What to run on.
pub struct Options {
    /// Budget.
    pub cfg: Config,
    /// Start from the board's own register table (false: an empty one, the regression mode).
    pub use_board_table: bool,
    /// Boards to borrow from (`None`: every embedded board but the target).
    pub borrow_from: Option<Vec<String>>,
    /// Boards never to borrow from.
    pub skip_boards: Vec<String>,
    /// A starting table that replaces the board's own (and `use_board_table`).
    pub start_table: Option<StrictTable>,
}

/// The result of a pass.
pub struct Report {
    /// The board id.
    pub board: String,
    /// The run.
    pub run: Run,
    /// A proposal per unknown read, then per unknown write, in order.
    pub proposals: Vec<Proposal>,
    /// Hook candidates.
    pub candidates: Vec<Candidate>,
    /// Boards that were consulted.
    pub known: Vec<String>,
    /// Rows the overlay already held.
    pub overlay_rows: usize,
    /// Of those, rows of grade `U`: kept so the run can go on, but not modelled (D6).
    pub overlay_unmodelled: usize,
    /// The machine's PM peer note (attached, switched off, or not attached and why); `None` for a board without a
    /// `pm_peer` group, whose PM mailbox polls then fall back to the latch (D8).
    pub pm_peer: Option<String>,
    /// Instructions of the last run that applied rows (from the overlay's history).
    pub previous: Option<u64>,
    /// What the board file says and the run showed about the parts of the program.
    pub facts: Facts,
    /// Known boards whose table has a read row for the register the run ended on: `(address, board)`.
    pub readers: Vec<(u32, String)>,
}

/// The parts of the program: what the board file names, and what the run came to.
#[derive(Clone, Debug, Default)]
pub struct Facts {
    /// The parts entered, in order: phase name, entry address, instruction count.
    pub entered: Vec<(String, u32, u64)>,
    /// Where the main program starts, if the board file says so.
    pub main_entry: Option<u32>,
    /// The boot addresses are guesses (a draft).
    pub guessed: bool,
    /// The main loop, if the board file names it.
    pub main_loop: Option<u32>,
    /// The board file names an interrupt handler, so the emulator delivers timer ticks.
    pub ticks: bool,
    /// Why the file does not match the board file, if it does not.
    pub mismatch: Option<String>,
    /// Answers taken from the overlay that nobody confirmed.
    pub overlay_reads: usize,
    /// Registers that already have an answer other than the last value written (board file or overlay).
    pub answered: Vec<u32>,
}

fn readers(r: &Run, known: &[Known]) -> Vec<(u32, String)> {
    let Some(address) = r.waited().map(|w| w.address) else { return Vec::new() };
    known
        .iter()
        .filter(|k| k.table.get(address).is_some_and(|e| e.access.allows(Kind::Read)))
        .map(|k| (address, k.id.clone()))
        .collect()
}

fn facts(m: &Machine, flash: &[u8], overlay: &Overlay) -> Facts {
    let b = m.board();
    let entry = |name: &str| {
        [Phase::Stage2, Phase::Prefix, Phase::App].into_iter().find(|p| p.name() == name).and_then(|p| b.phase_entry(p))
    };
    Facts {
        entered: m
            .milestones()
            .into_iter()
            .map(|(n, at)| (entry(&n).unwrap_or(b.boot.reset), n, at))
            .map(|(a, n, at)| (n, a, at))
            .collect(),
        main_entry: b.phase_entry(Phase::App),
        guessed: b.status("boot") == Some(Status::Guess),
        main_loop: b.hooks.main_loop,
        ticks: b.interrupt.handler.is_some(),
        mismatch: if b.identify.checks.is_empty() { None } else { b.check_image(flash).err() },
        answered: b
            .fixed_reads
            .iter()
            .map(|(a, _)| *a)
            .chain(overlay.rows.iter().filter(|r| r.model != "latch").map(|r| r.address))
            .collect(),
        overlay_reads: overlay.rows.iter().filter(|r| r.access.contains('r')).count(),
    }
}

/// One pass on `flash`.
///
/// # Errors
/// Whatever building the machine returns (a wrong image length, a table that cannot be read).
pub fn discover(flash: &[u8], board: Board, overlay: &Overlay, opts: &Options) -> EmuResult<Report> {
    let mut board = board;
    let mut table = if let Some(t) = &opts.start_table {
        t.clone()
    } else if opts.use_board_table {
        board.load_table()?
    } else {
        StrictTable::load("")?
    };
    overlay.apply(&mut table, &mut board);
    let base = table.clone();
    let id = board.id.clone();
    let mut m = Machine::with_board(flash, table, true, board)?;
    let pm_peer = m.pm_peer_note().map(str::to_owned);
    let mut r = run(&mut m, &base, opts.cfg);
    r.reads.iter_mut().filter(|u| is_closed(&id, u.address)).for_each(blank);
    let mut skip = opts.skip_boards.clone();
    skip.push(id.clone());
    let known: Vec<Known> = borrow::load_known(opts.borrow_from.as_deref(), &skip);
    let mut proposals: Vec<Proposal> = r.reads.iter().zip(&r.phases).map(|(u, ph)| propose(u, ph)).collect();
    for p in &mut proposals {
        borrow::apply(p, &known);
    }
    let first = proposals.len() as u32;
    for (n, w) in r.writes.iter().enumerate() {
        proposals.push(Proposal {
            id: format!("P{:04}", first + n as u32 + 1),
            address: w.address,
            width: 0,
            access: "w",
            phase: w.phase.clone(),
            class: crate::model::Class::Unknown,
            model: crate::model::Model::Latch,
            grade: 'C',
            needs_review: false,
            evidence: format!(
                "stored to {} time(s), first at pc {:#x}; a write-only row lets a strict run pass it",
                w.count, w.pc
            ),
            borrowed: Vec::new(),
            source: "own".to_owned(),
            closed: false,
        });
    }
    proposals.iter_mut().filter(|p| is_closed(&id, p.address)).for_each(seal);
    let cands = candidates(&r.flow);
    Ok(Report {
        board: id,
        known: known.iter().map(|k| k.id.clone()).collect(),
        overlay_rows: overlay.rows.len(),
        overlay_unmodelled: overlay.rows.iter().filter(|r| r.grade == 'U').count(),
        previous: overlay.history.iter().rev().find(|h| !h.applied.is_empty()).map(|h| h.instructions),
        pm_peer,
        facts: facts(&m, flash, overlay),
        readers: readers(&r, &known),
        run: r,
        proposals,
        candidates: cands,
    })
}

/// Factor by which a stalled poll's read limit grows when a round applied nothing (D1).
const POLL_STOP_GROWTH: u64 = 10;

/// The poll limit to retry with after a round that applied nothing, or `None` if there is nothing to retry. A run that
/// stopped on a poll no proposal could model (a latch that stalls with the polarity unknown) is not converged: the poll may
/// clear after more reads than the limit allowed (D2), so the conservative step is the same run with a larger limit, up to
/// `max`. The alternative (apply a guessed ready value to the stalling register) is not taken: it would claim a model the
/// run has not shown. A closed register is never waited for longer: the run ends there on purpose.
#[must_use]
pub fn next_poll_stop(report: &Report, cfg: &Config, max: u64) -> Option<u64> {
    let End::PollBlocked { address, .. } = report.run.end else { return None };
    if cfg.poll_stop >= max || is_closed(&report.board, address) {
        return None;
    }
    Some(cfg.poll_stop.saturating_mul(POLL_STOP_GROWTH).min(max))
}
