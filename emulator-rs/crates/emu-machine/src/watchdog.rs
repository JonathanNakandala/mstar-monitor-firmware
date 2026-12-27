//! The opt-in watchdog on the machine (`docs/watchdog.md`). It runs on the timer model's instruction clock, so attaching
//! it attaches the timer too. A machine without it runs and snapshots exactly as before.

use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};
use emu_devices::codec::{Reader, Writer};
use emu_devices::watchdog_block::{WatchdogBlock, WatchdogPort, WatchdogState};
use std::cell::RefCell;
use std::rc::Rc;

/// Ends a snapshot that carries watchdog state.
const MAGIC: &[u8; 8] = b"EMWDOG01";

fn invalid(what: &str) -> EmuError {
    EmuError::InvalidImage(format!("snapshot: the watchdog model {what}"))
}

impl Machine {
    /// Models the watchdog at `0xa0005800`: a run in which it is armed and not fed within its period stops with an error
    /// that says so. Also attaches the delay timer model. Calling it again does nothing.
    ///
    /// # Errors
    /// As [`Machine::attach_timer`].
    pub fn attach_watchdog(&mut self) -> EmuResult<()> {
        self.attach_timer()?;
        let per_ms = self.board.interrupt.instructions_per_tick;
        let Some(timer) = self.timer.as_mut() else { return Ok(()) };
        if timer.watchdog.is_some() {
            return Ok(());
        }
        let block = Rc::new(RefCell::new(WatchdogBlock::new(Rc::clone(&timer.clock), per_ms)?));
        timer.watchdog = Some(Rc::clone(&block));
        self.add_port(Box::new(WatchdogPort(block)));
        Ok(())
    }

    fn watchdog(&self) -> Option<&Rc<RefCell<WatchdogBlock>>> {
        self.timer.as_ref().and_then(|t| t.watchdog.as_ref())
    }

    /// The period and state of the attached watchdog (`None` without it).
    #[must_use]
    pub fn watchdog_state(&self) -> Option<WatchdogState> {
        self.watchdog().map(|w| w.borrow().state())
    }

    /// The expiry as an error that stops the run, with where the CPU is.
    pub(crate) fn watchdog_check(&self) -> EmuResult<()> {
        let Some(report) = self.watchdog().and_then(|w| w.borrow().report()) else { return Ok(()) };
        let c = &self.cpu;
        Err(EmuError::Stuck(format!(
            "{report}; stopped at instruction {} with pc {:#010x}, r9 {:#010x}",
            c.icount, c.pc, c.r[9]
        )))
    }

    /// Appends the watchdog state to a snapshot; without a watchdog the bytes are unchanged.
    pub(crate) fn watchdog_footer(&self, mut bytes: Vec<u8>) -> Vec<u8> {
        if let Some(s) = self.watchdog_state() {
            let mut w = Writer::new();
            for r in s.regs {
                w.u32(u32::from(r));
            }
            w.u64(s.armed).u64(s.restarted).u64(s.feeds);
            let state = w.finish();
            bytes.extend_from_slice(&state);
            bytes.extend_from_slice(&(state.len() as u32).to_le_bytes());
            bytes.extend_from_slice(MAGIC);
        }
        bytes
    }

    /// Splits the watchdog footer off `data` and decodes it; nothing changes yet.
    pub(crate) fn watchdog_decode<'a>(&self, data: &'a [u8]) -> EmuResult<(&'a [u8], Option<WatchdogState>)> {
        let body = match (data.strip_suffix(MAGIC.as_slice()), self.watchdog().is_some()) {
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
        let mut s = WatchdogState::default();
        for reg in &mut s.regs {
            *reg = u16::try_from(r.u32()?).map_err(|_| bad())?;
        }
        (s.armed, s.restarted, s.feeds) = (r.u64()?, r.u64()?, r.u64()?);
        r.done()?;
        Ok((data, Some(s)))
    }

    /// Puts the decoded state back.
    pub(crate) fn watchdog_restore(&mut self, state: Option<WatchdogState>) {
        if let (Some(w), Some(s)) = (self.watchdog(), state) {
            w.borrow_mut().set_state(s);
        }
    }
}
