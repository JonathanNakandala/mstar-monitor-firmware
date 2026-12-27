//! The event loop logic, independent of any window library: a backend forwards [`Input`] to [`App::on_input`], calls
//! [`App::tick`] once per redraw (about 60 times a second) and [`App::render`] to show what changed. Virtual time passes
//! only inside `tick` and `advance`, a fixed number of ticks per frame, so what appears depends on the inputs and their
//! frame numbers, never on wall time. Two rules keep the live loop usable: a key is held for at least one tick
//! however short the tap (a press and release in one redraw would never reach the firmware), later keys wait in a short
//! queue instead of being dropped; and once nothing has changed for a while a redraw runs only `idle_ticks` ticks, so
//! the menu's own inactivity timeout (about 17,000 ticks) lasts tens of seconds of wall time instead of half a second.

use crate::app_cmd::Boards;
use crate::app_ddc::DdcBox;
use crate::app_models::ModelUi;
use crate::app_source::Sources;
use crate::frame::{Frame, View};
use crate::hold::{Held, HoldMode, Source};
use crate::input::{Controls, Input};
use crate::panel::Layout;
use crate::sim::{Extra, Painter, Sim, Status};
use crate::state::Store;
use emu_osd::log::Entry;
use std::collections::VecDeque;

/// Redraws without any change after which the idle rate applies.
const QUIET_FRAMES: u32 = 16;

/// Whether the loop goes on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Flow {
    /// Keep running.
    Continue,
    /// The window was closed.
    Exit,
}

/// The loop state: the emulator side, the painter, the buttons and the last frames.
pub struct App<S: Sim, P: Painter> {
    pub(crate) sim: S,
    pub(crate) painter: P,
    /// Buttons and the keyboard table.
    pub controls: Controls,
    pub(crate) view: View,
    pub(crate) layout: Layout,
    pub(crate) ticks_per_frame: u32,
    pub(crate) idle_ticks: u32,
    pub(crate) quiet: u32,
    pub(crate) held: Option<Held>,
    /// What a button held on does.
    pub(crate) hold_mode: HoldMode,
    pub(crate) queue: VecDeque<Held>,
    pub(crate) status: Status,
    pub(crate) extra: Extra,
    /// Rolling checkpoints, slots and the flight recorder's files.
    pub(crate) sim_keys: Store,
    pub(crate) report: Option<std::path::PathBuf>,
    /// Commands, menu, speed, firmware folder.
    pub(crate) boards: Boards,
    /// What is plugged into the ports (the Source menu).
    pub(crate) sources: Sources,
    /// The opt-in models.
    pub(crate) models: ModelUi,
    pub(crate) help: bool,
    /// The DDC send box (key X).
    pub(crate) ddc: DdcBox,
    pub(crate) shot: bool,
    pub(crate) osd: Frame,
    pub(crate) dirty: bool,
    /// What the last press did (for `--debug-keys`): taken by [`App::take_press_note`].
    pub(crate) press_note: Option<String>,
}

impl<S: Sim, P: Painter> App<S, P> {
    /// A loop over `sim` and `painter`, showing `view` of the canvas, `ticks_per_frame` virtual ticks per redraw.
    #[must_use]
    pub fn new(sim: S, painter: P, view: View, ticks_per_frame: u32) -> Self {
        let controls = Controls::for_events(&sim.events());
        let (w, h) = view.size();
        let layout = Layout::new(w, h, controls.buttons.len());
        let osd = view.compose(painter.canvas());
        Self {
            sim,
            painter,
            controls,
            view,
            layout,
            ticks_per_frame,
            idle_ticks: 0,
            quiet: 0,
            held: None,
            hold_mode: HoldMode::Repeat,
            queue: VecDeque::new(),
            status: Status::default(),
            extra: Extra { hint: true, ..Extra::default() },
            sim_keys: Store::default(),
            report: None,
            boards: Boards::new(ticks_per_frame),
            sources: Sources::default(),
            models: ModelUi::default(),
            help: false,
            ddc: DdcBox::default(),
            shot: false,
            osd,
            dirty: true,
            press_note: None,
        }
    }

    /// Window size in pixels: the frame plus the strip.
    #[must_use]
    pub fn window_size(&self) -> (i32, i32) {
        (self.layout.w, self.layout.h)
    }

    /// The button held down, if any.
    #[must_use]
    pub fn held(&self) -> Option<usize> {
        self.held.map(|h| h.button)
    }

    /// The last status.
    #[must_use]
    pub fn status(&self) -> &Status {
        &self.status
    }

    /// Sets the idle rate: ticks per redraw once nothing has changed for a while (0: always `ticks_per_frame`).
    pub fn set_idle_ticks(&mut self, n: u32) {
        self.set_base_idle(n);
    }

    /// For a board whose firmware acts on how long a button is held (the Samsung).
    pub fn set_true_hold(&mut self, on: bool) {
        self.hold_mode = if on { HoldMode::Down } else { HoldMode::Repeat };
    }

    /// Shows or hides the "OK again for menu" hint of the Dell shortcut bar (on by default).
    pub fn set_hint(&mut self, on: bool) {
        self.extra.hint = on;
        self.dirty = true;
    }

    /// The board's closed-OSD UI states, for the strip's `OSD HIDDEN` (the map's `state.idle_ui`).
    pub fn set_idle_ui(&mut self, states: Vec<u32>) {
        self.extra.idle_ui = states;
        self.dirty = true;
    }

    /// Stops or resumes virtual time (the machine keeps its state).
    pub fn set_paused(&mut self, p: bool) {
        self.extra.paused = p;
        self.dirty = true;
    }

    /// True once after the screenshot key: the caller saves [`App::window_frame`] where it may.
    pub fn take_shot(&mut self) -> bool {
        std::mem::take(&mut self.shot)
    }

    pub(crate) fn fail(&mut self, e: &str) {
        self.extra.halted = Some(e.to_owned());
        self.dirty = true;
        self.more_halt(e);
    }

    /// Handles one input.
    ///
    /// # Errors
    /// None today: a stopped machine is shown in the strip (`HALTED`), not returned.
    pub fn on_input(&mut self, i: Input) -> Result<Flow, String> {
        if let Input::MouseMove(x, y) = i {
            // a pointer move is not activity for the idle rate; only an open menu looks at it
            self.menu_pointer(x, y, false);
            return Ok(Flow::Continue);
        }
        self.quiet = 0;
        match i {
            Input::KeyDown(k) => {
                if let Some(f) = self.loop_key(k) {
                    return Ok(f);
                }
                if let Some(b) = self.controls.button_for(k) {
                    self.press(b, Source::Keyboard(k));
                }
            }
            Input::KeyUp(k) => self.release(Source::Keyboard(k)),
            Input::MouseMove(..) => {}
            Input::MouseDown(x, y) => {
                if let Some(f) = self.menu_pointer(x, y, true) {
                    return Ok(f);
                }
                if let Some(b) = self.layout.hit(x, y) {
                    self.press(b, Source::Mouse);
                }
            }
            Input::MouseUp(..) => self.release(Source::Mouse),
            Input::FocusLost => self.release_all(),
            Input::Close => return Ok(Flow::Exit),
        }
        Ok(Flow::Continue)
    }

    /// Posts a named board event now (the start-up plug).
    ///
    /// # Errors
    /// An event the board does not have.
    pub fn post(&mut self, name: &str) -> Result<(), String> {
        self.quiet = 0;
        self.source_event(name)
    }

    /// A whole press of `key` outside the live hold logic (start-up presses): down, `hold` ticks, up, `gap` ticks.
    ///
    /// # Errors
    /// A key the board does not have.
    pub fn tap_now(&mut self, key: &str, hold: u32, gap: u32) -> Result<(), String> {
        self.sim.press(key)?;
        self.advance(hold)?;
        self.sim.release()?;
        self.advance(gap)
    }

    /// Labels the strip with the quirk that was applied at load.
    pub fn set_quirk_label(&mut self, id: &str) {
        self.extra.quirk = Some(format!("QUIRK {}", id.to_uppercase()));
        self.dirty = true;
    }

    /// The UI state for which the strip says that the menu timed out.
    pub fn set_timeout_ui(&mut self, state: Option<u32>) {
        self.extra.timeout_ui = state;
        self.dirty = true;
    }

    /// Runs `ticks` virtual ticks and repaints from what the firmware drew meanwhile. A machine error does not return:
    /// time stops and the strip says `HALTED` and why.
    ///
    /// # Errors
    /// None today (see [`App::on_input`]).
    pub fn advance(&mut self, ticks: u32) -> Result<(), String> {
        if self.extra.halted.is_some() || self.extra.paused {
            return Ok(());
        }
        if let Some(first) = self.press_part(ticks) {
            self.advance(first)?;
            return self.advance(ticks - first);
        }
        self.release_due();
        let b = match self.sim.run(ticks) {
            Ok(b) => b,
            Err(e) => {
                self.fail(&e);
                return Ok(());
            }
        };
        if let Some(h) = &mut self.held {
            h.down_ticks = h.down_ticks.saturating_add(ticks);
        }
        self.repeat_due();
        if self.held.is_none()
            && let Some(next) = self.queue.pop_front()
        {
            self.start(next);
        }
        let same =
            (&b.status.ui, &b.status.menu, &b.status.focus) == (&self.status.ui, &self.status.menu, &self.status.focus);
        let drew = self.painter.paint(&b.entries);
        if drew {
            self.osd = self.view.compose(self.painter.canvas());
            self.dirty = true;
        }
        if let Some(k) = b.entries.iter().rev().find_map(|e| if let Entry::Draw(d) = e { Some(d.kind) } else { None }) {
            self.extra.last_draw = Some(k);
        }
        self.extra.unpainted = self.painter.unpainted();
        self.extra.gradients = self.painter.gradients();
        self.quiet = if drew || !same || self.held.is_some() { 0 } else { self.quiet.saturating_add(1) };
        self.dirty |= !same;
        self.status = b.status;
        self.source_line();
        self.models_after_run();
        self.more_after_run(&b.entries);
        Ok(())
    }

    /// One redraw's worth of time (`idle_ticks` once the picture has been quiet for a while).
    ///
    /// # Errors
    /// As [`App::advance`].
    pub fn tick(&mut self) -> Result<(), String> {
        let quiet = self.quiet >= QUIET_FRAMES && self.status.tick >= self.sources.busy_until;
        let idle = self.idle_ticks > 0 && quiet && self.queue.is_empty();
        self.advance(if idle { self.idle_ticks } else { self.ticks_per_frame })
    }
}
