//! The instrumented run: single-steps a learn-mode machine, and for every register read the table has no row for records
//! where it happened, what the code does with the value, and how often it was read.

use crate::align::align;
use crate::flow::Flow;
use crate::hooks::LoopSeen;
use crate::model::UnknownRead;
use crate::tail::{State, Tail, TailTracker};
use crate::track::{Code, Site, Tracker};
use emu_aeon_decode::Insn;
use emu_bus::StrictTable;
use emu_core::EmuError;
use emu_machine::{Machine, Phase};

/// Records the bus trace holds before it is emptied.
const TRACE_CAP: usize = 1 << 16;

/// What bounds the run.
#[derive(Clone, Copy, Debug)]
pub struct Config {
    /// Instruction budget.
    pub steps: u64,
    /// Stop when one read site has read an unknown register this often (a poll that needs a model).
    pub poll_stop: u64,
}

impl Default for Config {
    fn default() -> Self {
        Self { steps: 2_000_000, poll_stop: 3000 }
    }
}

/// Why the run ended.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum End {
    /// The instruction budget was used up.
    Budget,
    /// A read site read an unknown register `poll_stop` times.
    PollBlocked {
        /// The register.
        address: u32,
        /// The read site.
        pc: u32,
    },
    /// The machine stopped with an error.
    Error(String),
}

/// A write to an address the table has no write row for.
#[derive(Clone, Debug)]
pub struct UnknownWrite {
    /// Register address.
    pub address: u32,
    /// pc of the block holding the store (the store itself when single-stepped).
    pub pc: u32,
    /// Instruction count at the first store.
    pub icount: u64,
    /// Stores to it.
    pub count: u64,
    /// Phase at the first store.
    pub phase: String,
}

/// The result of a run.
pub struct Run {
    /// Unknown reads in order of first occurrence.
    pub reads: Vec<UnknownRead>,
    /// Unknown writes in order of first occurrence.
    pub writes: Vec<UnknownWrite>,
    /// Phase name at the first read of each (parallel to `reads`).
    pub phases: Vec<String>,
    /// Why it ended.
    pub end: End,
    /// Instructions executed.
    pub icount: u64,
    /// pc at the end.
    pub pc: u32,
    /// Control-flow statistics for the hook candidates.
    pub flow: Flow,
    /// Polls that read one register at one pc many times and then went on: `(address, pc, reads at that pc)`, most first
    /// (a poll that clears slowly, as opposed to the one the run stopped on; D2). Counted as the poll limit counts.
    pub polled_sites: Vec<(u32, u32, u64)>,
    /// How the run ended (D4).
    pub tail: Tail,
    /// The error behind [`End::Error`].
    pub error: Option<EmuError>,
    /// How often and when the run came to the main loop the board file names (`None`: it names none, or never).
    pub main_loop: Option<LoopSeen>,
}

/// A register the run ended on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Waited {
    /// The register.
    pub address: u32,
    /// Where it is read.
    pub pc: u32,
    /// Reads.
    pub reads: u64,
    /// The run was ended for it; false if the budget ended first.
    pub ended: bool,
}

impl Run {
    /// The register the run ended on, if it ended on one: by the poll limit, by the emulator's own limit on reads without a
    /// write (`emu-bus`, `rules/poll.rs`), or because the last window was a closed loop that kept reading it.
    #[must_use]
    pub fn waited(&self) -> Option<Waited> {
        match &self.end {
            End::PollBlocked { address, pc } => {
                let reads = self.reads.iter().find(|u| u.address == *address).map_or(0, |u| u.count_at_pc);
                Some(Waited { address: *address, pc: *pc, reads, ended: true })
            }
            End::Error(_) => {
                let Some(EmuError::Stuck(text)) = &self.error else { return None };
                let (address, rest) = text.strip_prefix("register 0x")?.split_once(" read ")?;
                let address = u32::from_str_radix(address, 16).ok()?;
                let reads = rest.split_once(" times")?.0.parse().ok()?;
                let pc = self.tail.busiest.filter(|b| b.0 == address).map_or(self.pc, |b| b.1);
                Some(Waited { address, pc, reads, ended: true })
            }
            End::Budget if self.tail.state == State::Spinning => {
                self.tail.busiest.map(|(address, pc, reads)| Waited { address, pc, reads, ended: false })
            }
            End::Budget => None,
        }
    }
}

/// Most instructions between main-loop checkpoints (a short budget checkpoints every 64th of it).
const CHECKPOINT: u64 = 4_000_000;

/// Runs `m` (in learn mode) for the budget. `base` is the table the machine started with: a read it does not allow is
/// unknown. Whole blocks run, as in every other run of the machine; the pc of each access is recovered from the block's
/// decoded instructions (`align`). Nothing here changes the machine's behaviour: learn mode records the access.
pub fn run(m: &mut Machine, base: &StrictTable, cfg: Config) -> Run {
    m.set_bus_trace(TRACE_CAP);
    let start = m.cpu.icount;
    let (mut code, mut flow, mut t) = (Code::default(), Flow::default(), Tracker::new(base, cfg.poll_stop));
    let (mut seen, mut end) = (0usize, End::Budget);
    let every = (cfg.steps / 64).clamp(2_000, CHECKPOINT);
    let (mut tail, mut next_check) = (TailTracker::default(), every);
    let (named, mut passes, mut error) = (m.board().hooks.main_loop, None::<LoopSeen>, None);
    while m.cpu.icount - start < cfg.steps {
        let seen_before = seen;
        let ticked = m.pass_top();
        let tick_end = m.bus_trace().len();
        let (pc, icount, regs) = (m.cpu.pc, m.cpu.icount, m.cpu.r);
        let block = if ticked.is_ok() { code.block(m, pc) } else { Vec::new() };
        let stepped = ticked.and_then(|()| m.pass_body().map(|_| ()));
        let done = (m.cpu.icount - icount) as usize;
        let phase = m.phase().name();
        let ran: Vec<_> = block.iter().take(done).cloned().collect();
        let recs: Vec<_> = m.bus_trace().iter().skip(tick_end).map(|r| (r.address, r.size, r.write, r.value)).collect();
        for rec in m.bus_trace().iter().skip(seen).take(tick_end.saturating_sub(seen)) {
            let site = Site { pc, icount, phase, isr: true, exact: false, ret: None };
            flow.access(rec.address, rec.write);
            t.access(m, &mut code, &site, (rec.address, rec.size, rec.write, rec.value));
        }
        let placed = align(&ran, &regs, &recs);
        for (rec, at) in recs.iter().zip(&placed) {
            let at_pc = at.and_then(|i| ran.get(i)).map_or(pc, |d| d.0);
            let site = Site { pc: at_pc, icount, phase, isr: false, exact: at.is_some(), ret: flow.caller_ret() };
            flow.access(rec.0, rec.2);
            t.access(m, &mut code, &site, *rec);
        }
        seen = m.bus_trace().len();
        tail.pass(pc, icount - start, !recs.is_empty() || tick_end > seen_before);
        for (rec, at) in recs.iter().zip(&placed).filter(|(r, _)| !r.2) {
            tail.read(rec.0, at.and_then(|i| ran.get(i)).map_or(pc, |d| d.0));
        }
        if flow.main_from.is_none() && phase == Phase::App.name() {
            flow.main_from = Some(flow.insns);
        }
        if named.is_some_and(|a| ran.iter().any(|d| d.0 == a)) {
            let now = flow.insns;
            let seen = passes.get_or_insert(LoopSeen { head: named.unwrap_or(0), rounds: 0, first: now, last: now });
            (seen.rounds, seen.last) = (seen.rounds + 1, now);
        }
        if flow.insns >= next_check {
            flow.checkpoint();
            next_check = flow.insns + every;
        }
        if seen > TRACE_CAP / 2 {
            m.set_bus_trace(TRACE_CAP);
            seen = 0;
        }
        steps_into(&mut flow, &ran, m.cpu.pc, m.cpu.r[3]);
        if let Err(e) = stepped {
            end = End::Error(format!("{e} (pc {pc:#x}, after {} instructions)", m.cpu.icount - start));
            error = Some(e);
            break;
        }
        if let Some((address, pc)) = t.blocked {
            end = End::PollBlocked { address, pc };
            break;
        }
    }
    t.finish();
    let icount = m.cpu.icount - start;
    let tail = tail.finish(icount);
    Run {
        reads: t.reads,
        writes: t.writes,
        phases: t.phases,
        end,
        icount,
        pc: m.cpu.pc,
        flow,
        polled_sites: t.polled,
        tail,
        error,
        main_loop: passes,
    }
}

/// Feeds the executed instructions of a block to the flow statistics: only the last one can have been taken.
fn steps_into(flow: &mut Flow, ran: &[(u32, Insn, usize)], next: u32, r3: u32) {
    for (i, (pc, insn, len)) in ran.iter().enumerate() {
        let fall = pc.wrapping_add(*len as u32);
        let last = i + 1 == ran.len();
        let target = if last { next } else { fall };
        flow.insn(*pc, insn, *len, target, r3);
    }
}
