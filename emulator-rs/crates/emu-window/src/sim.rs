//! The emulator side, behind a trait so the loop can be tested without a machine: [`Sim`] posts keys and events and runs
//! virtual ticks; [`Painter`] turns new log entries into a canvas. [`EmuSim`] and [`RendererPainter`] are the real ones.

pub use crate::painter::{Painter, RendererPainter};
use crate::source_attach::SourceAttach;
pub use crate::status::{Extra, Status};
use emu_core::EmuResult;
use emu_keys::{Cmd, Driver, Probe};
use emu_machine::Machine;
use emu_osd::log::{Entry, OsdLog};

pub use crate::checkpoint::{Batch, Checkpoint, UNSUPPORTED};
/// The emulated board as the window sees it.
pub trait Sim {
    /// The board's event names (`key_press_*`, `source_*`, ...).
    fn events(&self) -> Vec<String>;
    /// Presses a key (name as in a key script) and keeps it down until [`Sim::release`].
    ///
    /// # Errors
    /// A name the board does not have, or a stopped machine.
    fn press(&mut self, key: &str) -> Result<(), String>;
    /// Releases all keys.
    ///
    /// # Errors
    /// A stopped machine.
    fn release(&mut self) -> Result<(), String>;
    /// Posts a named event.
    ///
    /// # Errors
    /// An event the board does not have, or a stopped machine.
    fn event(&mut self, name: &str) -> Result<(), String>;
    /// Runs at least `ticks` virtual ticks.
    ///
    /// # Errors
    /// A stopped machine.
    fn run(&mut self, ticks: u32) -> Result<Batch, String>;

    /// A short name of this run for file names: board and image (`dell-up2718q-1a2b3c4d`).
    fn identity(&self) -> String {
        "unknown".into()
    }
    /// Attaches the source schedule (none: takes an attached one off) and keeps the note with it for checkpoints.
    ///
    /// # Errors
    /// A schedule that is refused; [`UNSUPPORTED`] for any schedule by default.
    fn set_source(&mut self, s: SourceAttach) -> Result<(), String> {
        if s.schedule.is_some() { Err(UNSUPPORTED.into()) } else { Ok(()) }
    }
    /// The last [`Sim::set_source`] (or the one a rewind put back).
    fn source(&self) -> Option<SourceAttach> {
        None
    }
    /// Keeps the machine as it is now (about a millisecond for a booted board).
    ///
    /// # Errors
    /// [`UNSUPPORTED`] by default.
    fn checkpoint(&mut self) -> Result<Checkpoint, String> {
        Err(UNSUPPORTED.into())
    }
    /// Puts a checkpoint back and returns the OSD log from the start, for the painter to replay.
    ///
    /// # Errors
    /// [`UNSUPPORTED`] by default; a snapshot the machine refuses (nothing changes then).
    fn rewind(&mut self, _: &Checkpoint) -> Result<Vec<Entry>, String> {
        Err(UNSUPPORTED.into())
    }
    /// A checkpoint as the bytes of a checked state file (build, board, image and checksum are in it).
    ///
    /// # Errors
    /// [`UNSUPPORTED`] by default.
    fn export(&self, _: &Checkpoint) -> Result<Vec<u8>, String> {
        Err(UNSUPPORTED.into())
    }
    /// A state file's checkpoint, after every check.
    ///
    /// # Errors
    /// [`UNSUPPORTED`] by default; a state of another build, board or image, or a damaged one, with the reason.
    fn import(&self, _: &[u8]) -> Result<Checkpoint, String> {
        Err(UNSUPPORTED.into())
    }
    /// Sends a DDC/CI message (the bytes after the length byte) to the emulated machine and says what came back.
    ///
    /// # Errors
    /// What could not be done, in a few words.
    fn ddc(&mut self, _payload: &[u8]) -> Result<String, String> {
        Err("NO DDC ON THIS MACHINE".to_owned())
    }
    /// The machine's part of a flight-recorder report (registers, call stack, last instructions), for the halt `why`.
    fn report(&mut self, _why: &str) -> Option<String> {
        None
    }
    /// Whether an engine picture can be made ([`crate::models::Models::gfx`]).
    fn has_engine(&self) -> bool {
        false
    }
    /// Whether the engine picture may differ from the last [`Sim::engine_frame`].
    fn engine_changed(&self) -> bool {
        false
    }
    /// The engine's picture fitted into `size`, or `None` without an engine.
    fn engine_frame(&mut self, _size: (usize, usize), _background: u32) -> Option<crate::frame::Frame> {
        None
    }
    /// The strip's few words about the opt-in models.
    fn models_line(&mut self) -> Option<String> {
        None
    }
    /// What the opt-in models found, line by line.
    fn findings(&mut self) -> Vec<String> {
        vec!["THIS EMULATOR SIDE HAS NO MODELS".into()]
    }
    /// `len` bytes of the machine's memory at `addr` (a test and diagnostic read; no side effects), `None` if unsupported.
    fn peek(&self, _addr: u32, _len: usize) -> Option<Vec<u8>> {
        None
    }
}

/// The machine, a key driver and the hook log.
pub struct EmuSim {
    pub(crate) machine: Machine,
    pub(crate) driver: Driver,
    pub(crate) log: OsdLog,
    pub(crate) seen: usize,
    pub(crate) last_ui: Option<u32>,
    /// SHA-256 of the flash image, for the state files and the report (zeros until [`EmuSim::set_image`]).
    pub(crate) image: [u8; 32],
    /// The second rule family: the OSD engine stores are watched ([`emu_osd::cell::watch`]) and go into `log`.
    pub(crate) cell: bool,
    /// The attached source schedule and the window's note about it.
    pub(crate) source: SourceAttach,
    /// A key is down in the firmware: a run then comes back even if the firmware waits for the release in a handler.
    pub(crate) key_down: bool,
    /// The engine view attached at power-on, and whether its picture may have changed.
    pub(crate) engine: Option<emu_machine::EngineView>,
    pub(crate) engine_changed: bool,
}

/// Ticks past a run's end after which a firmware that has not come back to its main loop with a key down is interrupted,
/// so that the release can be posted.
const HELD_WAIT: u32 = 1000;

fn text(e: &impl std::fmt::Display) -> String {
    e.to_string()
}

impl EmuSim {
    /// Attaches a driver to a booted machine whose OSD hooks already fill `log`.
    ///
    /// # Errors
    /// As [`Driver::start`].
    pub fn new(mut machine: Machine, log: OsdLog, probe: Probe) -> EmuResult<Self> {
        let driver = Driver::start(&mut machine, probe, u32::MAX)?;
        let seen = log.len();
        Ok(Self {
            machine,
            driver,
            log,
            seen,
            last_ui: None,
            image: [0; 32],
            cell: false,
            source: SourceAttach::default(),
            key_down: false,
            engine: None,
            engine_changed: false,
        })
    }

    /// For a board whose menu is in the scaler OSD engine: `boot` are the stores made from power-on to now, and the watch
    /// of [`emu_osd::cell::watch`] is on the machine. Both go into the log as [`Entry::Cell`].
    #[must_use]
    pub fn with_cell(mut self, boot: Vec<(u16, u8)>) -> Self {
        self.cell = true;
        let tick = self.driver_tick();
        self.log.push(Entry::Cell { writes: boot, tick });
        self
    }

    /// Moves the watched stores into the log.
    pub(crate) fn drain_cell(&mut self, tick: u32) {
        if self.cell {
            let writes = emu_osd::cell::drain(&mut self.machine);
            if !writes.is_empty() {
                self.log.push(Entry::Cell { writes, tick });
            }
        }
    }

    pub(crate) fn driver_tick(&mut self) -> u32 {
        self.driver.record(&mut self.machine).map_or(0, |r| r.tick)
    }

    fn exec(&mut self, c: &Cmd) -> Result<(), String> {
        self.driver.exec(&mut self.machine, c, &mut |_| {}).map(|_| ()).map_err(|e| text(&e))
    }
}

impl Sim for EmuSim {
    fn events(&self) -> Vec<String> {
        self.machine.board().events.names().iter().map(|s| (*s).to_owned()).collect()
    }

    fn press(&mut self, key: &str) -> Result<(), String> {
        self.exec(&Cmd::Press(key.to_owned()))?;
        self.key_down = true;
        Ok(())
    }

    fn release(&mut self) -> Result<(), String> {
        self.exec(&Cmd::Event("key_release_all".into()))?;
        self.key_down = false;
        Ok(())
    }

    fn event(&mut self, name: &str) -> Result<(), String> {
        self.exec(&Cmd::Event(name.to_owned()))
    }

    fn identity(&self) -> String {
        self.identity_text()
    }

    fn set_source(&mut self, s: SourceAttach) -> Result<(), String> {
        self.apply_source(&s)?;
        self.source = s;
        Ok(())
    }

    fn source(&self) -> Option<SourceAttach> {
        Some(self.source.clone())
    }

    fn checkpoint(&mut self) -> Result<Checkpoint, String> {
        Ok(self.make_checkpoint())
    }

    fn rewind(&mut self, c: &Checkpoint) -> Result<Vec<Entry>, String> {
        self.put_back(c)
    }

    fn export(&self, c: &Checkpoint) -> Result<Vec<u8>, String> {
        Ok(self.to_state_file(c))
    }

    fn import(&self, data: &[u8]) -> Result<Checkpoint, String> {
        self.read_state_file(data)
    }

    fn ddc(&mut self, payload: &[u8]) -> Result<String, String> {
        self.send_ddc(payload)
    }

    fn report(&mut self, why: &str) -> Option<String> {
        Some(self.machine_report(why))
    }

    fn has_engine(&self) -> bool {
        self.engine.is_some()
    }

    fn engine_changed(&self) -> bool {
        self.engine_changed
    }

    fn engine_frame(&mut self, size: (usize, usize), background: u32) -> Option<crate::frame::Frame> {
        self.engine_picture(size, background)
    }

    fn models_line(&mut self) -> Option<String> {
        EmuSim::models_line(self)
    }

    fn findings(&mut self) -> Vec<String> {
        self.model_findings()
    }

    fn peek(&self, addr: u32, len: usize) -> Option<Vec<u8>> {
        self.machine.read_memory(addr, len).ok()
    }

    fn run(&mut self, ticks: u32) -> Result<Batch, String> {
        self.driver.set_yield_after(self.key_down.then_some(HELD_WAIT));
        self.exec(&Cmd::Wait(ticks))?;
        let r = self.driver.record(&mut self.machine).map_err(|e| text(&e))?;
        self.drain_cell(r.tick);
        self.follow_engine();
        if r.ui != self.last_ui {
            // a change of UI state is a marker (a state of 0x10 clears the canvas, as in the offline renderer)
            self.log.push(Entry::Mark { label: "ui".into(), tick: r.tick, ui: r.ui });
            self.last_ui = r.ui;
        }
        let entries = self.log.since(self.seen);
        self.seen += entries.len();
        Ok(Batch { entries, status: Status { tick: r.tick, ui: r.ui, menu: r.menu, focus: r.focus } })
    }
}
