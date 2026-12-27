//! The opt-in timer model on the machine (`docs/timer.md`): attaching it, running the core with its
//! instruction clock, and its part of a snapshot. A machine without it runs and snapshots exactly as before.

use crate::machine::Machine;
use crate::observe::Observed;
use crate::timer_clock::Clocked;
use emu_core::{EmuError, EmuResult};
use emu_devices::codec::{Reader, Writer};
use emu_devices::timer_block::{DELAY_TIMER_BASE, Delay, TimerBlock, TimerClock, TimerPort, TimerState};
use emu_devices::watchdog_block::WatchdogBlock;
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// Ends a snapshot that carries timer state.
const MAGIC: &[u8; 8] = b"EMTIMER1";

/// The attached timer and the clock it reads.
pub(crate) struct Timer {
    block: Rc<RefCell<TimerBlock>>,
    pub(crate) clock: TimerClock,
    pub(crate) watchdog: Option<Rc<RefCell<WatchdogBlock>>>,
}

impl Timer {
    fn parts(&self) -> (TimerClock, Rc<Cell<u64>>) {
        let never = || Rc::new(Cell::new(u64::MAX));
        (Rc::clone(&self.clock), self.watchdog.as_ref().map_or_else(never, |w| w.borrow().deadline()))
    }
}

fn invalid(what: &str) -> EmuError {
    EmuError::InvalidImage(format!("snapshot: the timer model {what}"))
}

impl Machine {
    /// Replaces the constant answer of the delay timer at `0xa0005844` with the counting model, on virtual time:
    /// `interrupt.instructions_per_tick` instructions are one millisecond. Attach it before running; `icount` then
    /// differs from a run without it, because the firmware's delays take instructions. Calling it again does nothing.
    ///
    /// # Errors
    /// `InvalidArgument` if the board says 0 instructions per tick.
    pub fn attach_timer(&mut self) -> EmuResult<()> {
        if self.timer.is_some() {
            return Ok(());
        }
        let clock: TimerClock = Rc::new(Cell::new(self.cpu.icount));
        let per_ms = self.board.interrupt.instructions_per_tick;
        let block = Rc::new(RefCell::new(TimerBlock::new(DELAY_TIMER_BASE, Rc::clone(&clock), per_ms)?));
        self.add_port(Box::new(TimerPort(Rc::clone(&block))));
        self.timer = Some(Timer { block, clock, watchdog: None });
        Ok(())
    }

    /// The one-shot delays the firmware triggered on the model (empty without it).
    #[must_use]
    pub fn timer_delays(&self) -> Vec<Delay> {
        self.timer.as_ref().map(|t| t.block.borrow().delays().to_vec()).unwrap_or_default()
    }

    /// One block (or one instruction) on the model's clock, observed if an observer is installed.
    pub(crate) fn step_clocked(&mut self, single: bool) -> EmuResult<()> {
        let Some((clock, deadline)) = self.timer.as_ref().map(Timer::parts) else { return Ok(()) };
        clock.set(self.cpu.icount);
        self.watchdog_check()?;
        let result = if self.obs.active {
            let phase = self.phase().name();
            self.obs.begin_block(self.cpu.pc, self.cpu.icount, phase);
            let mut seen = Observed { map: &mut self.map, obs: &mut self.obs };
            let mut mem = Clocked { inner: &mut seen, clock, deadline };
            if single { self.cpu.step(&mut mem) } else { self.cpu.step_block(&mut mem) }
        } else {
            let mut mem = Clocked { inner: &mut self.map, clock, deadline };
            if single { self.cpu.step(&mut mem) } else { self.cpu.step_block(&mut mem) }
        };
        self.watchdog_check()?;
        result
    }

    /// The nested tick handler on the model's clock, observed if an observer is installed.
    pub(crate) fn run_tick_handler_clocked(&mut self, budget: u64) -> EmuResult<()> {
        let Some((clock, deadline)) = self.timer.as_ref().map(Timer::parts) else { return Ok(()) };
        clock.set(self.cpu.icount);
        let ret = self.board.interrupt.return_address;
        self.watchdog_check()?;
        if !self.obs.active {
            let result = self.cpu.run_nested(&mut Clocked { inner: &mut self.map, clock, deadline }, ret, budget);
            self.watchdog_check()?;
            return result;
        }
        let phase = self.phase().name();
        self.obs.begin_block(self.board.interrupt.handler.unwrap_or(0), self.cpu.icount, phase);
        self.obs.set_tick(true);
        let mut seen = Observed { map: &mut self.map, obs: &mut self.obs };
        let result = self.cpu.run_nested(&mut Clocked { inner: &mut seen, clock, deadline }, ret, budget);
        self.obs.set_tick(false);
        self.watchdog_check()?;
        result
    }

    /// Appends the timer state to a snapshot; without a timer the bytes are unchanged.
    pub(crate) fn timer_footer(&self, mut bytes: Vec<u8>) -> Vec<u8> {
        if let Some(t) = &self.timer {
            let s = t.block.borrow().state();
            let mut w = Writer::new();
            w.u32(u32::from(s.control)).u32(s.limit).bool(s.started.is_some()).u64(s.started.unwrap_or(0));
            let state = w.finish();
            bytes.extend_from_slice(&state);
            bytes.extend_from_slice(&(state.len() as u32).to_le_bytes());
            bytes.extend_from_slice(MAGIC);
        }
        bytes
    }

    /// Splits the timer footer off `data` and decodes it; nothing changes yet.
    pub(crate) fn timer_decode<'a>(&self, data: &'a [u8]) -> EmuResult<(&'a [u8], Option<TimerState>)> {
        let body = data.strip_suffix(MAGIC.as_slice());
        let body = match (body, self.timer.is_some()) {
            (None, false) => return Ok((data, None)),
            (Some(_), false) => return Err(invalid("was on when this snapshot was made; this machine has none")),
            (None, true) => return Err(invalid("is on here but the snapshot was made without it")),
            (Some(body), true) => body,
        };
        let bad = || invalid("footer is damaged");
        let (body, len) = body.split_last_chunk::<4>().ok_or_else(bad)?;
        let at = body.len().checked_sub(u32::from_le_bytes(*len) as usize).ok_or_else(bad)?;
        let (data, state) = body.split_at_checked(at).ok_or_else(bad)?;
        let mut r = Reader::new(state);
        let control = u16::try_from(r.u32()?).map_err(|_| bad())?;
        let (limit, running, start) = (r.u32()?, r.bool()?, r.u64()?);
        r.done()?;
        Ok((data, Some(TimerState { control, limit, started: running.then_some(start) })))
    }

    /// Puts the decoded state back, after `cpu.icount` is restored.
    pub(crate) fn timer_restore(&mut self, state: Option<TimerState>) {
        if let (Some(t), Some(s)) = (&self.timer, state) {
            t.clock.set(self.cpu.icount);
            t.block.borrow_mut().set_state(s);
        }
    }
}
