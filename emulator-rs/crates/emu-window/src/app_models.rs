//! The loop's part of the opt-in models: the second (engine) picture, the findings panel, the settings profile list
//! and the board events the menu can post.

use crate::app::App;
use crate::command::{Command, Outcome};
use crate::frame::Frame;
use crate::menu_models::ModelMenu;
use crate::sim::{Painter, Sim};
use std::path::PathBuf;

/// Redraws between two looks at the models when nothing else asks for one.
const EVERY: u32 = 30;

/// What the loop keeps about the models.
#[derive(Debug, Default)]
pub(crate) struct ModelUi {
    engine_on: bool,
    engine: Option<Frame>,
    findings_on: bool,
    lines: Vec<String>,
    age: u32,
    profiles: Vec<PathBuf>,
    profile: Option<PathBuf>,
}

/// The board whose settings store is understood.
const PROFILE_BOARD: &str = "dell-up2718q";

impl<S: Sim, P: Painter> App<S, P> {
    /// The profiles the File menu offers.
    pub fn set_profiles(&mut self, files: Vec<PathBuf>) {
        self.models.profiles = files;
    }

    /// The profile this loop was booted with (marked in the menu).
    pub fn set_current_profile(&mut self, file: Option<PathBuf>) {
        if let Some(f) = file.as_ref().filter(|f| !self.models.profiles.contains(f)) {
            self.models.profiles.push(f.clone());
        }
        self.models.profile = file;
    }

    /// The image running now.
    #[must_use]
    pub fn current_profile(&self) -> Option<&std::path::Path> {
        self.models.profile.as_deref()
    }

    /// Whether the engine picture is the one shown.
    #[must_use]
    pub fn engine_shown(&self) -> bool {
        self.models.engine_on
    }

    /// The findings panel's lines, if it is open.
    #[must_use]
    pub fn findings_lines(&self) -> Option<&[String]> {
        self.models.findings_on.then_some(self.models.lines.as_slice())
    }

    pub(crate) fn model_menu(&self) -> ModelMenu {
        ModelMenu {
            profiles: self.models.profiles.clone(),
            profile: self.models.profile.clone(),
            profile_ok: self.sim.identity().starts_with(PROFILE_BOARD),
            has_engine: self.sim.has_engine(),
            engine_on: self.models.engine_on,
            findings_on: self.models.findings_on,
            events: self
                .sim
                .events()
                .into_iter()
                .filter(|e| !e.starts_with("key_") && !e.starts_with("source_"))
                .collect(),
        }
    }

    /// The picture under the overlays: the OSD of the draw hooks, or the engine's.
    pub(crate) fn picture(&self) -> Frame {
        match &self.models.engine {
            Some(f) if self.models.engine_on => f.clone(),
            _ => self.osd.clone(),
        }
    }

    fn refresh_engine(&mut self) {
        let Some(f) = self.sim.engine_frame(self.view.size(), self.view.background) else { return };
        if self.models.engine.as_ref() != Some(&f) {
            self.models.engine = Some(f);
            self.dirty = true;
        }
    }

    fn refresh_findings(&mut self) {
        let lines = self.sim.findings();
        if self.models.lines != lines {
            self.models.lines = lines;
            self.dirty = true;
        }
    }

    /// After a run of ticks (and after a restore): the strip's model words and, while shown, the picture and the panel.
    pub(crate) fn models_after_run(&mut self) {
        self.models.age += 1;
        let due = self.models.age >= EVERY;
        if due {
            self.models.age = 0;
        }
        if due || self.extra.models.is_none() || self.extra.halted.is_some() {
            let line = self.sim.models_line();
            self.dirty |= line != self.extra.models;
            self.extra.models = line;
        }
        if self.models.engine_on && (due || self.sim.engine_changed()) {
            self.refresh_engine();
        }
        if self.models.findings_on && due {
            self.refresh_findings();
        }
    }

    /// The commands of this module.
    pub(crate) fn run_model(&mut self, c: Command) -> Result<Outcome, String> {
        match c {
            Command::ToggleEngine => {
                if !self.sim.has_engine() {
                    return Err("NO ENGINE PICTURE: START WITH --gfx-view".into());
                }
                self.models.engine_on = !self.models.engine_on;
                if self.models.engine_on {
                    self.refresh_engine();
                }
            }
            Command::ToggleFindings => {
                self.models.findings_on = !self.models.findings_on;
                if self.models.findings_on {
                    self.refresh_findings();
                }
            }
            Command::PostEvent(name) => {
                self.post(&name)?;
                self.say(&format!("POSTED {name}"));
            }
            Command::SelectProfile(p) => {
                if !self.sim.identity().starts_with(PROFILE_BOARD) {
                    return Err("SETTINGS PROFILES ARE FOR THE DELL UP2718Q ONLY".into());
                }
                if !self.can_switch() {
                    return Err("THIS WINDOW CANNOT LOAD ANOTHER IMAGE".into());
                }
                return Ok(Outcome::Profile(p));
            }
            _ => {}
        }
        self.dirty = true;
        Ok(Outcome::Done)
    }

    pub(crate) fn inherit_models(&mut self, old: &Self) {
        for p in &old.models.profiles {
            if !self.models.profiles.contains(p) {
                self.models.profiles.push(p.clone());
            }
        }
        self.models.findings_on = old.models.findings_on;
        self.models.engine_on = old.models.engine_on && self.sim.has_engine();
        if self.models.engine_on {
            self.refresh_engine();
        }
    }
}
