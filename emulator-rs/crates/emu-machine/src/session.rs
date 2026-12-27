//! The long-run session of Python `running.Session`: the application after the first main-loop pass, with the two
//! stand-ins the results depend on, standby and buttons, and the record of module calls.
//!
//! * standby: with no video signal the application ends in a routine that never returns; for a long run it is made to
//!   return (or, unsuppressed, the run ends with [`RunEnd::Standby`]).
//! * buttons: the standby CPU publishes the key byte at its XDATA 0x5f80; the application's read of it
//!   (`PM_READ` 0x2112e6) returns the value set with [`Session::set_key`].
//!
//! The addresses are the Dell reference values below; a session takes the ones of the machine's board profile
//! (`hooks.standby`, `hooks.pm_read`, `hooks.pm_key_xdata`, `hooks.module_load`, `hooks.main_loop`,
//! `interrupt.tick_word`) and installs no hook for an address the board does not have.

use crate::consts::BOOT_LIMIT;
use crate::machine::Machine;
use emu_aeon_exec::HookAction;
use emu_core::{Addr, EmuResult, Width};
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// The routine that never returns on the monitor (no video signal); Dell reference value of `hooks.standby`.
pub const STANDBY: u32 = 0x21_1372;
/// `(8051 XDATA address) -> byte`, over the bridge at registers 0x3c00..0x3c06; Dell reference of `hooks.pm_read`.
pub const PM_READ: u32 = 0x21_12E6;
/// The XDATA address of the key byte; Dell reference of `hooks.pm_key_xdata`.
pub const KEY_XDATA: u32 = 0x5F80;
/// The module entry (`fwtool.module.LOAD`): the stock code calls it with the user module; hooked to record calls.
/// Dell reference of `hooks.module_load`.
pub const MODULE_LOAD: u32 = 0x53_2520;

/// Instructions between the looks at the clock of [`Session::pass_before`].
const YIELD_CHECK: u64 = 500_000;
/// The same for [`Session::pass_to_release_wait`]: shorter, so that the release is posted close to the time asked for.
const RELEASE_CHECK: u64 = 50_000;

/// Why a [`Session::run`] ended without an error.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RunEnd {
    /// The requested virtual time passed.
    Time,
    /// The standby routine was reached with suppression off.
    Standby,
}

/// A session on a machine; its hooks stay installed until [`Session::close`].
pub struct Session {
    start: u32,
    key: Rc<Cell<u32>>,
    stopped: Rc<Cell<bool>>,
    calls: Rc<RefCell<Vec<u32>>>,
    standby: Rc<RefCell<Vec<u32>>>,
    /// Main-loop passes made so far.
    pub passes: u64,
}

fn elapsed(mem: &mut dyn emu_aeon_exec::CpuMemory, word: u32, start: u32) -> EmuResult<u32> {
    Ok(mem.load(Addr::new(word), Width::Word)?.wrapping_sub(start))
}

impl Session {
    /// Starts a session: records the start time and installs the hooks the board has an address for.
    ///
    /// # Errors
    /// A failed load of the tick word (a board without one has no virtual time).
    pub fn attach(machine: &mut Machine, standby_suppressed: bool) -> EmuResult<Self> {
        let start = machine.now()?;
        let word = machine.tick_word()?.get();
        let hooks = machine.board.hooks.clone();
        machine.set_key(0);
        let s = Self {
            start,
            key: machine.key_cell(),
            stopped: Rc::new(Cell::new(false)),
            calls: Rc::default(),
            standby: Rc::default(),
            passes: 0,
        };
        if let Some(address) = hooks.module_load {
            let calls = Rc::clone(&s.calls);
            machine.cpu.add_hook(
                address,
                Box::new(move |_, mem| {
                    calls.borrow_mut().push(elapsed(mem, word, start)?);
                    Ok(HookAction::Run)
                }),
            );
        }
        if let Some(address) = hooks.standby {
            let (standby, stopped) = (Rc::clone(&s.standby), Rc::clone(&s.stopped));
            machine.cpu.add_hook(
                address,
                Box::new(move |c, mem| {
                    standby.borrow_mut().push(elapsed(mem, word, start)?);
                    if standby_suppressed {
                        return Ok(HookAction::Goto(c.r[9]));
                    }
                    stopped.set(true);
                    Ok(HookAction::Stop)
                }),
            );
        }
        if let (Some(address), Some(key_xdata)) = (hooks.pm_read, hooks.pm_key_xdata) {
            s.hook_bridge(machine, address, key_xdata, hooks.pm_xdata.clone());
        }
        Ok(s)
    }

    /// The hook on the bridge read: a received message byte, the key byte, the board's fixed bytes, else the stock read.
    fn hook_bridge(&self, machine: &mut Machine, address: u32, key_xdata: u32, fixed: Vec<(u32, u8)>) {
        let (key, xdata) = (Rc::clone(&self.key), Rc::clone(&machine.bridge.xdata));
        machine.bridge.session = true;
        machine.cpu.add_hook(
            address,
            Box::new(move |c, _| {
                let received = xdata.borrow().get(&c.r[3]).copied();
                let value = if let Some(byte) = received {
                    u32::from(byte)
                } else if c.r[3] == key_xdata {
                    key.get()
                } else if let Some((_, byte)) = fixed.iter().find(|(a, _)| *a == c.r[3]) {
                    u32::from(*byte)
                } else {
                    return Ok(HookAction::Run);
                };
                let back = c.r[9];
                c.return_from(value);
                Ok(HookAction::Goto(back))
            }),
        );
    }

    /// Removes the hooks.
    pub fn close(&self, machine: &mut Machine) {
        let h = &machine.board.hooks;
        for address in [h.module_load, h.standby, h.pm_read].into_iter().flatten() {
            machine.cpu.remove_hook(address);
        }
        machine.bridge.session = false;
        machine.install_fifo_hook();
    }

    /// The key byte the application's read of the standby CPU's XDATA 0x5f80 returns (bit per button).
    pub fn set_key(&self, key: u32) {
        self.key.set(key);
    }

    /// Virtual ticks since the session started.
    ///
    /// # Errors
    /// A failed load of the tick word.
    pub fn elapsed(&self, machine: &mut Machine) -> EmuResult<u32> {
        Ok(machine.now()?.wrapping_sub(self.start))
    }

    /// Ticks (tick word values) of each call of the module entry.
    #[must_use]
    pub fn module_calls(&self) -> Vec<u32> {
        self.calls.borrow().clone()
    }

    /// Ticks of each arrival at the standby routine.
    #[must_use]
    pub fn standby_calls(&self) -> Vec<u32> {
        self.standby.borrow().clone()
    }

    /// One main-loop pass; returns false if the run ended in standby.
    ///
    /// # Errors
    /// As [`Machine::run_until`].
    pub fn pass(&mut self, machine: &mut Machine) -> EmuResult<bool> {
        self.stopped.set(false);
        let main_loop = machine.main_loop()?;
        machine.run_until(&[main_loop], BOOT_LIMIT)?;
        self.passes += 1;
        Ok(!self.stopped.get())
    }

    /// As [`Session::pass`], but gives up in the middle of the pass once [`Session::elapsed`] has reached `deadline`
    /// (looked at every [`YIELD_CHECK`] instructions); the next pass goes on from there. For a host that must get control
    /// back while the firmware waits in a handler for something only the host can do (a key let go). Returns false if the
    /// pass is not finished.
    ///
    /// # Errors
    /// As [`Machine::run_until`].
    pub fn pass_before(&mut self, machine: &mut Machine, deadline: u32) -> EmuResult<bool> {
        self.stopped.set(false);
        let main_loop = machine.main_loop()?;
        loop {
            let check = machine.cpu.icount.saturating_add(YIELD_CHECK);
            let pc = machine.run_loop(BOOT_LIMIT, false, |m| m.cpu.pc == main_loop || m.cpu.icount >= check)?;
            if pc == main_loop || machine.cpu.icount < check {
                self.passes += 1;
                return Ok(true);
            }
            if self.elapsed(machine)? >= deadline {
                return Ok(false);
            }
        }
    }

    /// As [`Session::pass`], but once [`Session::elapsed`] has reached `deadline` it also returns when the firmware is at
    /// the board's `hooks.key_release_wait` address, the spin loop of the timed delay. The key handler delays repeatedly
    /// while a key is held, so this is where a release can be posted; with no key held any other delay call ends the wait
    /// there too. Returns false in that case; the next pass goes on from there. A board without the hook gets exactly
    /// [`Session::pass`].
    ///
    /// # Errors
    /// As [`Machine::run_until`].
    pub fn pass_to_release_wait(&mut self, machine: &mut Machine, deadline: u32) -> EmuResult<bool> {
        let Some(wait) = machine.board.hooks.key_release_wait else {
            return self.pass(machine).map(|_| true);
        };
        self.stopped.set(false);
        let main_loop = machine.main_loop()?;
        let start = machine.cpu.icount;
        loop {
            let late = self.elapsed(machine)? >= deadline;
            let check = machine.cpu.icount.saturating_add(RELEASE_CHECK);
            let left = BOOT_LIMIT.saturating_sub(machine.cpu.icount - start);
            let mut look = false;
            let pc = machine.run_loop(left, false, |m| {
                if m.cpu.pc == main_loop || (late && m.cpu.pc == wait) {
                    return true;
                }
                look = m.cpu.icount >= check;
                look
            })?;
            if !look {
                if late && pc == wait {
                    return Ok(false);
                }
                self.passes += 1;
                return Ok(true);
            }
        }
    }

    /// Runs main-loop passes until `ticks` more virtual ticks have passed.
    ///
    /// # Errors
    /// As [`Machine::run_until`].
    pub fn run(&mut self, machine: &mut Machine, ticks: u32) -> EmuResult<RunEnd> {
        let until = self.elapsed(machine)?.wrapping_add(ticks);
        while self.elapsed(machine)? < until {
            if !self.pass(machine)? {
                return Ok(RunEnd::Standby);
            }
        }
        Ok(RunEnd::Time)
    }
}
