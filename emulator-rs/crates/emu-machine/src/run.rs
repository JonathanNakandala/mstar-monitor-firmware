//! The run loop and the scenario helpers built on it.

use crate::consts::{BOOT_LIMIT, Phase};
use crate::machine::Machine;
use emu_aeon_exec::HookAction;
use emu_core::{EmuError, EmuResult};

impl Machine {
    /// The top of one pass of the Python `Cpu.run` loop: delivers the tick event if `icount >= next_event`.
    ///
    /// # Errors
    /// Whatever the tick handler's code returns.
    pub fn pass_top(&mut self) -> EmuResult<()> {
        if self.cpu.icount >= self.cpu.next_event {
            self.tick()?;
        }
        if self.jitter.is_some() {
            self.jitter_step();
        } else {
            self.pm_after_delay();
        }
        if self.events.is_some() {
            self.events_poll()?;
        }
        Ok(())
    }

    /// The rest of the pass: the hook at `pc`, then one whole block (up to 64 instructions). Returns false if the
    /// hook asked to stop the run (Python: it returned `None`).
    ///
    /// # Errors
    /// Any error of the hook or block.
    pub fn pass_body(&mut self) -> EmuResult<bool> {
        let pc = self.cpu.pc;
        match self.cpu.run_hook(&mut self.map, pc)? {
            Some(HookAction::Stop) => return Ok(false),
            Some(HookAction::Goto(next)) => {
                self.cpu.pc = next;
                if next != pc {
                    return Ok(true);
                }
            }
            Some(HookAction::Run) | None => {}
        }
        if let Some(ring) = self.obs.ring.as_mut() {
            ring.push(self.cpu.pc, self.cpu.icount);
        }
        let (start, icount, logged) = (self.cpu.pc, self.cpu.icount, self.release.len());
        let stepped = self.step_observed();
        if self.release.len() > logged {
            self.note_release(logged, start, icount);
        }
        stepped?;
        Ok(!(self.obs.active && self.obs.stopped.is_some()))
    }

    /// Names the block that wrote the release register and says so on stderr.
    #[allow(clippy::print_stderr)]
    fn note_release(&self, from: usize, pc: u32, icount: u64) {
        for w in self.release.attribute(from, pc, icount) {
            eprintln!("board {}: {w}", self.board.id);
        }
    }

    /// The loop of the Python `Cpu.run`, until `stop` says so: per pass [`Machine::pass_top`], the stop test (not on the
    /// very first pass unless `first_counts`), then [`Machine::pass_body`]. Returns the pc it stopped at.
    ///
    /// # Errors
    /// `Stuck` when more than `limit` instructions run without stopping; any error of a block, hook or tick.
    pub fn run_loop(&mut self, limit: u64, first_counts: bool, mut stop: impl FnMut(&Self) -> bool) -> EmuResult<u32> {
        let budget = self.cpu.icount.saturating_add(limit);
        let mut first = true;
        self.obs.stopped = None;
        loop {
            self.pass_top()?;
            if self.obs.active && self.obs.stopped.is_some() {
                return Ok(self.cpu.pc);
            }
            if (first_counts || !first) && stop(self) {
                return Ok(self.cpu.pc);
            }
            first = false;
            if !self.pass_body()? {
                return Ok(self.cpu.pc);
            }
            if self.cpu.icount > budget {
                return Err(EmuError::Stuck(format!("{limit} instructions without stopping; pc {:#x}", self.cpu.pc)));
            }
        }
    }

    /// Runs until `pc` is in `stop`.
    ///
    /// # Errors
    /// As [`Machine::run_loop`].
    pub fn run_until(&mut self, stop: &[u32], limit: u64) -> EmuResult<u32> {
        self.run_loop(limit, false, |m| stop.contains(&m.cpu.pc))
    }

    /// Runs passes until at least `n` more instructions have executed. The unit is a Python block (up to 64
    /// instructions), so `icount` can end a little past the target; it is exactly the Python machine's count at that
    /// block boundary.
    ///
    /// # Errors
    /// As [`Machine::run_loop`].
    pub fn step(&mut self, n: u64) -> EmuResult<()> {
        let target = self.cpu.icount.saturating_add(n);
        self.run_loop(n.saturating_add(self.irq_budget() + 64), true, |m| m.cpu.icount >= target).map(|_| ())
    }

    /// Runs to the entry of `phase` (stage 2 at 0x01000100, prefix at 0x200100, application at 0x29DD5B): the hook there
    /// has not run yet, so [`Machine::phase`] still names the previous phase.
    ///
    /// # Errors
    /// As [`Machine::run_until`], including `CrcLoop` and the assert trap; `InvalidArgument` for stage 1.
    pub fn run_to_phase(&mut self, phase: Phase) -> EmuResult<u32> {
        let entry = self.board.phase_entry(phase).ok_or_else(|| {
            EmuError::InvalidArgument(format!("board {} has no entry for {} to run to", self.board.id, phase.name()))
        })?;
        self.run_until(&[entry], BOOT_LIMIT)
    }

    /// Runs the main loop (passes between [`MAIN_LOOP`] calls) until `ticks` of virtual time (the tick word) have passed,.
    /// Returns the passes made.
    ///
    /// # Errors
    /// As [`Machine::run_until`]; also a failed load of the tick word.
    pub fn run_ticks(&mut self, ticks: u32, limit: u64) -> EmuResult<u64> {
        let start = self.now()?;
        let main_loop = self.main_loop()?;
        let mut passes = 0;
        while self.now()?.wrapping_sub(start) < ticks {
            self.run_until(&[main_loop], limit)?;
            passes += 1;
        }
        Ok(passes)
    }

    /// The link register value [`Machine::call`] sets: a function that returns to it ends the call. Nothing is ever
    /// executed there.
    pub const CALL_RETURN: u32 = 0x0FFF_FFE0;

    /// The most arguments [`Machine::call`] passes (r3 to r8, the AEON argument registers).
    pub const CALL_MAX_ARGS: usize = 6;

    /// Calls the function at `addr` as firmware would: r3.. = `args`, r9 (link) = [`Machine::CALL_RETURN`], pc = `addr`,
    /// then runs until the pc is [`Machine::CALL_RETURN`] or one of `stops`, a hook stops, or `limit` instructions pass.
    /// Returns the pc it stopped at; the result of a normal return is in r11 (`cpu.r[11]`). Registers, memory and the
    /// rest of the state are left as the function left them; save a snapshot first to undo it.
    ///
    /// # Errors
    /// `InvalidArgument` for more than [`Machine::CALL_MAX_ARGS`] arguments; `Stuck` when `limit` is exceeded (the
    /// machine stays where it stopped); any error of a block, hook or tick.
    pub fn call(&mut self, addr: u32, args: &[u32], stops: &[u32], limit: u64) -> EmuResult<u32> {
        if args.len() > Self::CALL_MAX_ARGS {
            return Err(EmuError::InvalidArgument(format!(
                "{} arguments, at most {}",
                args.len(),
                Self::CALL_MAX_ARGS
            )));
        }
        for (slot, value) in self.cpu.r.iter_mut().skip(3).zip(args) {
            *slot = *value;
        }
        self.cpu.r[9] = Self::CALL_RETURN;
        self.cpu.pc = addr;
        self.run_loop(limit, false, |m| m.cpu.pc == Self::CALL_RETURN || stops.contains(&m.cpu.pc))
    }
}
