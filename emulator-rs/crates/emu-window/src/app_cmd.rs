//! The loop's commands: [`App::run`] does what a [`Command`] says, whether a key or a menu item sent it; the menu's
//! state, the speed, step and reset, and the firmware folder list live here. The window and the loader are the backend's:
//! a command that needs them comes back as an [`Outcome`].

use crate::app::{App, Flow};
use crate::command::{Command, Outcome, Speed};
use crate::library::{self, Candidate, Root};
use crate::menu::{MenuState, MenuTree};
use crate::menu_draw::MenuUi;
use crate::scale::ViewScale;
use crate::sim::{Checkpoint, Painter, Sim};
use crate::state::SLOTS;
use std::path::PathBuf;

/// Most redraws one `Step` runs.
const STEP_MAX: u32 = 1000;

/// What the commands keep between calls.
#[derive(Debug, Default)]
pub(crate) struct Boards {
    speed: Speed,
    base_ticks: u32,
    base_idle: u32,
    start: Option<Checkpoint>,
    library_roots: Vec<Root>,
    pub(crate) scale: ViewScale,
    library: Vec<Candidate>,
    current: Option<PathBuf>,
    can_switch: bool,
    pub(crate) ui: MenuUi,
    pending: Option<Outcome>,
}

impl Boards {
    pub(crate) fn new(ticks: u32) -> Self {
        Self { base_ticks: ticks, ..Self::default() }
    }
}

impl<S: Sim, P: Painter> App<S, P> {
    /// Keeps the machine as it is now as the state `Reset` returns to (call right after the start-up settle).
    pub fn mark_start(&mut self) {
        self.boards.start = self.sim.checkpoint().ok();
    }

    /// The speed now.
    #[must_use]
    pub fn speed(&self) -> Speed {
        self.boards.speed
    }

    /// Scales the ticks of a redraw (and the idle rate) by `s`.
    pub fn set_speed(&mut self, s: Speed) {
        self.boards.speed = s;
        self.ticks_per_frame = s.scale(self.boards.base_ticks);
        self.idle_ticks = s.scale(self.boards.base_idle);
        self.dirty = true;
    }

    /// Sets the ticks of a redraw and the idle rate directly (speed 1x): for measuring how long a press must last.
    pub fn set_ticks(&mut self, ticks: u32, idle: u32) {
        self.boards.base_ticks = ticks;
        self.boards.base_idle = idle;
        self.set_speed(Speed::One);
    }

    pub(crate) fn set_base_idle(&mut self, n: u32) {
        self.boards.base_idle = n;
        self.idle_ticks = self.boards.speed.scale(n);
    }

    /// Uses `dir` as the one firmware folder (its own files only) and scans it.
    pub fn set_library_dir(&mut self, dir: PathBuf) {
        self.set_library_roots(vec![Root { dir, depth: 0 }]);
    }

    /// Uses these search roots and scans them.
    pub fn set_library_roots(&mut self, roots: Vec<Root>) {
        self.boards.library = library::scan_roots(&roots);
        self.boards.library_roots = roots;
    }

    /// The images found by the last scan.
    #[must_use]
    pub fn library(&self) -> &[Candidate] {
        &self.boards.library
    }

    /// The image running now (marked in the list).
    pub fn set_current_firmware(&mut self, path: PathBuf) {
        self.boards.current = Some(path);
    }

    /// The image running now.
    #[must_use]
    pub fn current_firmware(&self) -> Option<&std::path::Path> {
        self.boards.current.as_deref()
    }

    /// The backend can load another image (the menu items are greyed otherwise).
    pub fn set_can_switch(&mut self, on: bool) {
        self.boards.can_switch = on;
    }

    pub(crate) fn can_switch(&self) -> bool {
        self.boards.can_switch
    }

    /// Draws the menu bar always (no native bar); without it the drawn menu shows only while open (key M).
    pub fn set_menu_bar(&mut self, on: bool) {
        self.boards.ui.bar = on;
        self.dirty = true;
    }

    /// The next thing a key or click asked of the backend (a firmware to load, a file to show).
    pub fn take_outcome(&mut self) -> Option<Outcome> {
        self.boards.pending.take()
    }

    /// Carries over what belongs to the window, not to the image, from the loop being replaced.
    pub fn inherit(&mut self, old: &Self) {
        if let Some(d) = old.sim_keys.dir() {
            let _ = self.sim_keys.set_dir(d.to_path_buf());
        }
        self.sim_keys.auto_every = old.sim_keys.auto_every;
        self.sim_keys.slot = old.sim_keys.slot;
        self.boards.library_roots.clone_from(&old.boards.library_roots);
        self.boards.library.clone_from(&old.boards.library);
        self.boards.can_switch = old.boards.can_switch;
        self.inherit_sources(old);
        self.inherit_models(old);
        self.boards.scale = old.boards.scale;
        self.boards.ui.bar = old.boards.ui.bar;
        self.boards.base_idle = if self.boards.base_idle == 0 { old.boards.base_idle } else { self.boards.base_idle };
        self.set_speed(old.boards.speed);
        self.extra.slot = old.extra.slot;
    }

    /// Replaces this loop by `new` (another image) and carries over the window's own settings.
    pub fn swap_in(&mut self, mut new: Self) {
        new.inherit(self);
        *self = new;
    }

    /// Shows a few words in the strip (a refusal, a result) and notes them in the report's log.
    pub fn notice(&mut self, text: &str) {
        self.say(text);
    }

    /// What the menu shows now.
    #[must_use]
    pub fn menu_state(&self) -> MenuState {
        let id = self.sim.identity();
        let filled = (1..=SLOTS).filter(|n| self.sim_keys.slot_path(&id, *n).is_some_and(|p| p.is_file())).collect();
        MenuState {
            paused: self.extra.paused,
            halted: self.extra.halted.is_some(),
            slot: self.sim_keys.slot,
            filled,
            can_rewind: !self.sim_keys.auto.is_empty(),
            can_reset: self.boards.start.is_some(),
            has_report: self.report.is_some(),
            speed: self.boards.speed,
            library: self.boards.library.clone(),
            current: self.boards.current.clone(),
            can_switch: self.boards.can_switch,
            scale: self.boards.scale,
            sources: self.source_menu(),
            models: self.model_menu(),
        }
    }

    /// The menus now.
    #[must_use]
    pub fn menu_tree(&self) -> MenuTree {
        MenuTree::build(&self.menu_state())
    }

    fn step(&mut self, n: u32) -> Result<(), String> {
        if !self.extra.paused {
            return Err("STEP NEEDS PAUSE".into());
        }
        self.extra.paused = false;
        let ran = (0..n.clamp(1, STEP_MAX)).try_for_each(|_| self.advance(self.ticks_per_frame));
        self.extra.paused = true;
        self.dirty = true;
        ran
    }

    fn reset(&mut self) -> Result<(), String> {
        let c = self.boards.start.clone().ok_or("NO START STATE TO RESET TO")?;
        self.restore(&c, true)?;
        self.say("RESET");
        Ok(())
    }

    fn pick(&mut self, n: Option<u8>) {
        if let Some(n) = n.filter(|n| (1..=SLOTS).contains(n)) {
            self.sim_keys.slot = n;
            self.extra.slot = Some(n);
        }
    }

    /// Does what `c` says.
    ///
    /// # Errors
    /// What the command could not do, in a few words (a firmware command without a loader, a step while running).
    pub fn run(&mut self, c: Command) -> Result<Outcome, String> {
        self.quiet = 0;
        match c {
            Command::Pause => self.set_paused(true),
            Command::Resume => self.set_paused(false),
            Command::TogglePause => self.set_paused(!self.extra.paused),
            Command::Reset => self.reset()?,
            Command::Step(n) => self.step(n)?,
            Command::Speed(s) => self.set_speed(s),
            Command::SaveSlot(n) => {
                self.pick(n);
                self.save_slot();
            }
            Command::LoadSlot(n) => {
                self.pick(n);
                self.load_slot();
            }
            Command::PickSlot(by) => self.pick_slot(by),
            Command::Rewind => self.rewind(),
            Command::Screenshot => self.shot = true,
            Command::WriteReport => self.write_report("requested with F8 or the Debug menu"),
            Command::ShowReport => {
                return self.report.clone().map(Outcome::Reveal).ok_or_else(|| "NO REPORT YET".to_owned());
            }
            Command::SelectFirmware(p) if self.boards.can_switch => return Ok(Outcome::Firmware(p)),
            Command::SelectFirmware(_) => return Err("THIS WINDOW CANNOT LOAD ANOTHER IMAGE".into()),
            Command::Rescan => {
                let roots = self.boards.library_roots.clone();
                self.set_library_roots(roots);
                self.rescan_sources();
                self.dirty = true;
            }
            Command::Zoom(z) => self.zoom(z),
            Command::Smooth => self.smooth(),
            Command::Help => {
                self.help = !self.help;
                self.dirty = true;
            }
            Command::ToggleMenu => {
                self.boards.ui.toggle();
                self.dirty = true;
            }
            Command::Quit => return Ok(Outcome::Exit),
            Command::Source { port, verb } => self.source_verb(&port, &verb)?,
            Command::OpenSource(p) => self.open_source(&p)?,
            c @ (Command::ToggleEngine
            | Command::ToggleFindings
            | Command::PostEvent(_)
            | Command::SelectProfile(_)) => return self.run_model(c),
        }
        Ok(Outcome::Done)
    }

    /// `run` for the inputs: an error shows in the strip; what needs the backend is kept for [`App::take_outcome`].
    pub(crate) fn dispatch(&mut self, c: Command) -> Flow {
        match self.run(c) {
            Ok(Outcome::Exit) => return Flow::Exit,
            Ok(Outcome::Done) => {}
            Ok(o) => self.boards.pending = Some(o),
            Err(e) => self.say(&e),
        }
        Flow::Continue
    }

    /// The search roots of the firmware list.
    #[must_use]
    pub fn library_roots(&self) -> &[Root] {
        &self.boards.library_roots
    }

    /// The drawn menu's state, for the frame.
    pub(crate) fn menu_ui(&self) -> &MenuUi {
        &self.boards.ui
    }
}
