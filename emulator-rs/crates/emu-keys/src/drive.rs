//! The driver: runs key commands on a booted machine in virtual ticks. Time passes only inside `wait` and `tap`, through
//! main-loop passes of a [`Session`] exactly as `Session::run` does (a wait of N ticks ends at the first pass that
//! reaches N), so a script replays to the same machine states every time and the same way the stored Python walks did.
//! Keys are posted as the board's own events (`Machine::post_event`).

use crate::script::{Cmd, key_event};
use emu_core::{EmuError, EmuResult};
use emu_machine::{Machine, Session};
use std::fmt::Write;

/// What the state record reads besides the tick and instruction counts: addresses of bytes in the application.
#[derive(Clone, Debug, Default)]
pub struct Probe {
    /// UI state byte.
    pub ui_state: Option<u32>,
    /// Page variable (a word).
    pub page_var: Option<u32>,
    /// Focus window (a half word).
    pub focus_word: Option<u32>,
    /// Names of UI state values (`menu` in the record), `(value, name)`.
    pub names: Vec<(u32, String)>,
}

/// The names of the Dell UP2718Q's UI state values (the `menu` field of a record): the values the walks pass through.
pub const DELL_UI_NAMES: [(u32, &str); 8] = [
    (0x10, "picture"),
    (0x17, "shortcut-bar"),
    (0x18, "main-menu"),
    (0x1c, "panel"),
    (0x20, "menu-panel"),
    (0x21, "personalize-panel"),
    (0x22, "others-panel"),
    (0x02, "no-signal"),
];

impl Probe {
    /// This probe with the UI state names `names` (`(value, name)`), replacing any it had.
    #[must_use]
    pub fn with_names(mut self, names: &[(u32, &str)]) -> Self {
        self.names = names.iter().map(|(v, n)| (*v, (*n).to_owned())).collect();
        self
    }
}

/// The one-line state after a slice.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Record {
    /// Virtual ticks since the session started.
    pub tick: u32,
    /// Executed instructions.
    pub icount: u64,
    /// The key byte the firmware reads.
    pub key: u32,
    /// UI state byte.
    pub ui: Option<u32>,
    /// Name of the UI state, if the probe knows it.
    pub menu: Option<String>,
    /// Page variable.
    pub page: Option<u32>,
    /// Focus window id.
    pub focus: Option<u32>,
}

impl Record {
    /// `tick=N icount=N key=0x.. ui=0x.. menu=name page=N focus=N` (unknown fields are left out).
    #[must_use]
    pub fn line(&self) -> String {
        let mut s = format!("tick={} icount={} key={:#04x}", self.tick, self.icount, self.key);
        if let Some(u) = self.ui {
            let _ = write!(s, " ui={u:#04x}");
        }
        if let Some(m) = &self.menu {
            let _ = write!(s, " menu={m}");
        }
        if let Some(p) = self.page {
            let _ = write!(s, " page={p}");
        }
        if let Some(f) = self.focus {
            let _ = write!(s, " focus={f}");
        }
        s
    }
}

/// What the driver tells the caller about while it runs.
pub enum Observed<'a> {
    /// A slice of time ended.
    Slice(&'a Record),
    /// An event was posted.
    Posted(&'a str),
    /// A marker (explicit, or the end of a `tap`) with the record at that point.
    Mark(&'a str, &'a Record),
    /// The `state` command.
    State(&'a Record),
}

/// A session on a machine plus the key script's bookkeeping.
pub struct Driver {
    session: Session,
    probe: Probe,
    slice: u32,
    events: Vec<String>,
    yield_after: Option<u32>,
}

impl Driver {
    /// Attaches a session (standby suppressed) to a machine at its main loop; `slice` is the report interval in ticks.
    ///
    /// # Errors
    /// As [`Session::attach`]; a zero slice.
    pub fn start(m: &mut Machine, probe: Probe, slice: u32) -> EmuResult<Self> {
        if slice == 0 {
            return Err(EmuError::InvalidArgument("a slice is at least 1 tick".into()));
        }
        let events = m.board().events.names().iter().map(|s| (*s).to_owned()).collect();
        Ok(Self { session: Session::attach(m, true)?, probe, slice, events, yield_after: None })
    }

    /// With `Some(n)`, a wait also ends in the middle of a main-loop pass that is still running `n` ticks after the time
    /// asked for ([`Session::pass_before`]); the next wait goes on from there. Off at the start: scripts run whole passes,
    /// except where the board names the delay loop for posting a key release ([`Session::pass_to_release_wait`]).
    pub fn set_yield_after(&mut self, ticks: Option<u32>) {
        self.yield_after = ticks;
    }

    /// The state record now.
    ///
    /// # Errors
    /// A failed load of the tick word.
    pub fn record(&self, m: &mut Machine) -> EmuResult<Record> {
        let tick = self.session.elapsed(m)?;
        let byte = |a: Option<u32>, n: usize| {
            a.and_then(|a| m.read_memory(a, n).ok()).map(|b| b.iter().rev().fold(0u32, |v, x| v << 8 | u32::from(*x)))
        };
        let ui = byte(self.probe.ui_state, 1);
        let menu = ui.and_then(|u| self.probe.names.iter().find(|(v, _)| *v == u).map(|(_, n)| n.clone()));
        Ok(Record {
            tick,
            icount: m.cpu.icount,
            key: m.key(),
            ui,
            menu,
            page: byte(self.probe.page_var, 4),
            focus: byte(self.probe.focus_word, 2),
        })
    }

    fn wait(&mut self, m: &mut Machine, ticks: u32, obs: &mut dyn FnMut(Observed)) -> EmuResult<()> {
        let until = self.session.elapsed(m)?.wrapping_add(ticks);
        let mut next = self.session.elapsed(m)?.wrapping_add(self.slice);
        while self.session.elapsed(m)? < until {
            let whole = match self.yield_after {
                None => self.session.pass_to_release_wait(m, until)?,
                Some(n) => self.session.pass_before(m, until.wrapping_add(n))?,
            };
            let now = self.session.elapsed(m)?;
            if now >= next || now >= until {
                obs(Observed::Slice(&self.record(m)?));
                next = now.wrapping_add(self.slice);
            }
            if !whole {
                break;
            }
        }
        Ok(())
    }

    fn post(m: &mut Machine, name: &str, obs: &mut dyn FnMut(Observed)) -> EmuResult<()> {
        m.post_event(name)?;
        obs(Observed::Posted(name));
        Ok(())
    }

    /// Runs one command. Returns false for `quit`.
    ///
    /// # Errors
    /// An emulator error (the machine stopped), or a key or event name the board does not have.
    pub fn exec(&mut self, m: &mut Machine, cmd: &Cmd, obs: &mut dyn FnMut(Observed)) -> EmuResult<bool> {
        let key = |name: &str, events: &[String]| key_event(name, events).map_err(EmuError::InvalidArgument);
        match cmd {
            Cmd::Event(name) => Self::post(m, name, obs)?,
            Cmd::Press(k) => {
                let ev = key(k, &self.events)?;
                Self::post(m, &ev, obs)?;
            }
            Cmd::Wait(n) => self.wait(m, *n, obs)?,
            Cmd::Tap { key: k, hold, gap } => {
                let ev = key(k, &self.events)?;
                Self::post(m, &ev, obs)?;
                self.wait(m, *hold, obs)?;
                Self::post(m, "key_release_all", obs)?;
                self.wait(m, *gap, obs)?;
                let r = self.record(m)?;
                obs(Observed::Mark(&format!("tap {k}"), &r));
            }
            Cmd::Mark(label) => {
                let r = self.record(m)?;
                obs(Observed::Mark(label, &r));
            }
            Cmd::State => {
                let r = self.record(m)?;
                obs(Observed::State(&r));
            }
            Cmd::Quit => return Ok(false),
        }
        Ok(true)
    }

    /// Removes the session's hooks.
    pub fn close(&self, m: &mut Machine) {
        self.session.close(m);
    }
}
