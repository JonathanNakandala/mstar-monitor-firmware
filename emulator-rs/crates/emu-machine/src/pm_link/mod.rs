//! The PM 8051 of a board next to the application, with its front-end chip on UART 1. Built only by
//! [`Machine::attach_pm_peer`] for a board whose profile has a `pm_peer` group.
//!
//! What runs: the real PM code of bank 0 (masked: the key range is never read, bank 1 never opened) on the `emu-i8051`
//! core with the serial model on, the bank-1 stand-in of the profile (the Keil bank-switch trampolines are copied from
//! bank 0, every other bank-1 address is a `RET`, so a banked helper returns at once; report), a mailbox window
//! shared with the application's register bank `0x1033`, and the front end on UART 1.
//!
//! Time: the PM boots to the main-loop top when the link is attached and then stands still until the application rings
//! the doorbell (`0x1033c0`) for the first time; from then on it runs `1 / ap_instructions_per_pm_instruction`
//! instructions per application instruction, brought up to date at every machine tick and after every skipped
//! `delay_ms` (each skipped tick is worth a tick period of application instructions). Reply timing comes from the
//! serial model (instruction counts at the PM's baud rate), never from wall time. Not modelled: anything the PM does
//! besides the mailbox (buttons, power sequencing, LEDs) and the PM-to-AP channel at `0x1033f1..f9` beyond the window.

mod build;
mod serial_codec;
mod state;
mod window;

use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};
use emu_devices::front_end::FrontEnd;
use emu_i8051::Cpu8051;
use std::cell::RefCell;
use std::rc::Rc;
use window::{ApPort, Shared};

/// The PM core and everything around it.
pub(crate) struct PmLink {
    pub(crate) core: Cpu8051,
    pub(crate) shared: Rc<Shared>,
    pub(crate) front: Rc<RefCell<FrontEnd>>,
    ap_per_pm: u64,
    /// `(application icount, PM icount)` when the doorbell first rang.
    pub(crate) origin: Option<(u64, u64)>,
    /// The machine's total of skipped `delay_ms` ticks as far as the PM has been given that time.
    pub(crate) delayed_seen: u64,
    error: Option<String>,
}

impl PmLink {
    /// Under jitter: runs `n` more PM instructions, the first time noting where the PM started.
    pub(crate) fn grant(&mut self, ap_icount: u64, n: u64) {
        if self.origin.is_none() {
            self.origin = Some((ap_icount, self.core.icount));
        }
        self.run_to(self.core.icount.saturating_add(n));
    }

    fn run_to(&mut self, target: u64) {
        while self.error.is_none() && self.core.icount < target {
            if let Err(e) = self.core.run((target - self.core.icount).min(4096)) {
                self.error = Some(format!("{e} (pm pc {:#06x})", self.core.pc));
            }
        }
    }

    /// Brings the PM up to the application's instruction count `ap_icount`, plus the ticks skipped in `delay_ms` since
    /// the last call (`delayed` is their running total, `per_tick` the application instructions in a tick). Delays
    /// before the doorbell give nothing.
    fn advance(&mut self, ap_icount: u64, delayed: u64, per_tick: u64) {
        let skipped = delayed.saturating_sub(self.delayed_seen);
        self.delayed_seen = delayed;
        if self.error.is_some() {
            return;
        }
        if self.origin.is_none() {
            if !self.shared.activated.get() {
                return;
            }
            self.origin = Some((ap_icount, self.core.icount));
        }
        let (a0, mut p0) = self.origin.unwrap_or_default();
        if skipped > 0 {
            // The time is added to the PM's side of the origin, which the snapshot already carries.
            p0 = p0.saturating_add(skipped.saturating_mul(per_tick) / self.ap_per_pm);
            self.origin = Some((a0, p0));
        }
        self.run_to(p0 + ap_icount.saturating_sub(a0) / self.ap_per_pm);
    }
}

/// Where the PM link stands.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PmStatus {
    /// The application has rung the doorbell, so the PM is running alongside it.
    pub activated: bool,
    /// Instructions the PM has executed (the boot window included).
    pub pm_icount: u64,
    /// The core's error, if it stopped.
    pub error: Option<String>,
}

impl Machine {
    /// Builds the PM core of this board from `image` (the flash image the machine was built from) and puts its mailbox
    /// window under the application's register bank `0x1033` (it takes the place of any `mailbox-hello` stub there).
    /// Attach before running the application: the PM boots now, and the snapshots of this machine carry the link.
    ///
    /// # Errors
    /// `InvalidArgument` if the board has no `pm_peer` group or a link is already attached; `InvalidImage` if the image
    /// has no bank 0 at the profile's offset; `Stuck` or a core error if the PM does not boot.
    pub fn attach_pm_peer(&mut self, image: &[u8]) -> EmuResult<()> {
        let id = self.board.id.clone();
        let profile =
            self.board.pm_peer().ok_or_else(|| EmuError::InvalidArgument(format!("board {id}: no $.pm_peer")))?;
        if self.pm_link.is_some() {
            return Err(EmuError::InvalidArgument("a PM link is already attached".into()));
        }
        let shared = Shared::new();
        let (core, front) = build::pm_core(image, &profile, &shared)?;
        self.regs.borrow_mut().add_port(Box::new(ApPort(Rc::clone(&shared))));
        let ap_per_pm = u64::from(profile.ap_per_pm.value);
        let delayed_seen = self.shared.delayed.get();
        self.pm_link = Some(PmLink { core, shared, front, ap_per_pm, origin: None, delayed_seen, error: None });
        Ok(())
    }

    /// Called by the machine builders: attaches the link when the profile has a `pm_peer` group that is on by default,
    /// from the flash image the machine was built from (the PM's bank 0 lives in it). Never an error: if the image has no
    /// usable bank 0 (a short or synthetic image, a patched PM) the board keeps its stub and the note says why.
    pub(crate) fn attach_default_pm_peer(&mut self, image: &[u8]) {
        if self.board.pm_peer_disabled() {
            self.pm_note = Some(
                "pm peer: not attached (disabled: --no-pm-peer or the API switch); mailbox-hello stub in use".into(),
            );
            return;
        }
        let Some(p) = self.board.pm_peer().filter(|p| p.attach_by_default) else { return };
        self.pm_note = Some(match self.attach_pm_peer(image) {
            Ok(()) => format!(
                "pm peer: attached (PM bank 0 from the flash image at {:#x}+{:#x}, {} masked range(s) never read, bank 1 not read; {})",
                p.flash_offset.value,
                p.length.value,
                p.masked.len(),
                if p.acks.is_empty() {
                    "evidence-only front end".to_owned()
                } else {
                    format!("{} acknowledged posted request(s) [I]", p.acks.len())
                }
            ),
            Err(e) => format!("pm peer: not attached ({e}); mailbox-hello stub in use"),
        });
    }

    /// One line on the PM link for run output and `emu info`: attached (and where the bank came from), switched off, or
    /// not attached (and why). `None` for a board without a `pm_peer` group.
    #[must_use]
    pub fn pm_peer_note(&self) -> Option<&str> {
        self.pm_note.as_deref()
    }

    /// The front end on the PM's UART 1 (frame log, unanswered count, scripted replies), if a link is attached.
    #[must_use]
    pub fn pm_front_end(&self) -> Option<Rc<RefCell<FrontEnd>>> {
        self.pm_link.as_ref().map(|l| Rc::clone(&l.front))
    }

    /// The PM core, for inspection (XDATA, registers, the UART 1 capture).
    #[must_use]
    pub fn pm_core(&self) -> Option<&Cpu8051> {
        self.pm_link.as_ref().map(|l| &l.core)
    }

    /// Whether the PM runs, how far it has come and whether it stopped.
    #[must_use]
    pub fn pm_status(&self) -> Option<PmStatus> {
        let l = self.pm_link.as_ref()?;
        Some(PmStatus { activated: l.origin.is_some(), pm_icount: l.core.icount, error: l.error.clone() })
    }

    /// Called at the top of every tick.
    pub(crate) fn pm_advance(&mut self) {
        let now = self.cpu.icount;
        let jittered = self.jitter.is_some();
        let (delayed, per_tick) = (self.shared.delayed.get(), self.board.interrupt.instructions_per_tick);
        if let Some(l) = self.pm_link.as_mut().filter(|_| !jittered) {
            l.advance(now, delayed, per_tick);
        }
        if let Some(d) = self.dell_pm.as_mut().filter(|_| !jittered) {
            d.advance(now, delayed, per_tick);
        }
    }

    /// Called at the top of a run pass: a `delay_ms` skipped since the PM last ran gives it that time at once, so that
    /// its reply can be there when the application looks again.
    pub(crate) fn pm_after_delay(&mut self) {
        let delayed = self.shared.delayed.get();
        if self.pm_link.as_ref().is_some_and(|l| l.delayed_seen != delayed)
            || self.dell_pm.as_ref().is_some_and(|d| d.delayed_seen != delayed)
        {
            self.pm_advance();
        }
    }
}
