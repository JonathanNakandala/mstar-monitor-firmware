//! The loop's part of the source menu: a verb or an opened file becomes a schedule ([`Panel`]) which the
//! emulator side attaches ([`Sim::set_source`]); checkpoints and state files carry it, so rewind, reset and the slots put
//! the same sources back.

use crate::app::App;
use crate::sim::{Painter, Sim};
use crate::source_attach::SourceAttach;
use crate::source_menu::SourceMenu;
use crate::source_panel::{Lowering, Panel, Verb};
use std::path::{Path, PathBuf};

/// Largest source file the window reads.
const MAX_FILE: u64 = 64 * 1024;
/// Ticks after a source change that run at the full rate: the firmware takes up to about 22,000 to answer one (the
/// no-signal walk), which at the idle rate would be half a minute.
const BUSY_TICKS: u32 = 25_000;

/// What the loop keeps about sources.
#[derive(Debug, Default)]
pub(crate) struct Sources {
    pub(crate) panel: Panel,
    /// Files the menu offers to open.
    pub(crate) files: Vec<PathBuf>,
    given: Vec<PathBuf>,
    /// The idle rate does not apply before this tick.
    pub(crate) busy_until: u32,
}

/// `.mstarfw/sources/*.json` above the working directory.
fn scan() -> Vec<PathBuf> {
    let Some(cwd) = std::env::current_dir().ok() else { return Vec::new() };
    let Some(dir) = cwd.ancestors().map(|d| d.join(".mstarfw/sources")).find(|d| d.is_dir()) else { return Vec::new() };
    let Ok(read) = std::fs::read_dir(dir) else { return Vec::new() };
    let mut out: Vec<PathBuf> = read.filter_map(Result::ok).map(|e| e.path()).collect();
    out.retain(|p| p.extension().is_some_and(|x| x == "json") && p.is_file());
    out.sort();
    out
}

impl<S: Sim, P: Painter> App<S, P> {
    /// Gives the loop the board's source map (call before the start-up plug).
    pub fn set_source_board(&mut self, board: &str) {
        self.set_source_panel(Panel::new(board));
    }

    /// Gives the loop a source panel (call before the start-up plug).
    pub fn set_source_panel(&mut self, panel: Panel) {
        self.sources.panel = panel;
        self.rescan_sources();
        self.source_line();
    }

    /// The port state (tests and tools).
    #[must_use]
    pub fn source_panel(&self) -> &Panel {
        &self.sources.panel
    }

    /// Offers `path` in the menu's list of source files (besides `.mstarfw/sources/`).
    pub fn add_source_file(&mut self, path: PathBuf) {
        self.sources.given.push(path);
        self.rescan_sources();
    }

    pub(crate) fn rescan_sources(&mut self) {
        let mut files = self.sources.given.clone();
        files.extend(scan().into_iter().filter(|p| !self.sources.given.contains(p)));
        self.sources.files = files;
    }

    pub(crate) fn inherit_sources(&mut self, old: &Self) {
        self.sources.given.clone_from(&old.sources.given);
        self.rescan_sources();
    }

    pub(crate) fn source_menu(&self) -> SourceMenu {
        let halted = self.extra.halted.is_some();
        SourceMenu::of(&self.sources.panel, &self.sources.files, self.status.tick, halted)
    }

    /// Refreshes the status line's words about the sources.
    pub(crate) fn source_line(&mut self) {
        let line = self.sources.panel.line(self.status.tick);
        if line != self.extra.source {
            self.extra.source = line;
            self.dirty = true;
        }
    }

    fn ready(&self) -> Result<(), String> {
        if self.extra.halted.is_some() { Err("HALTED: REWIND OR LOAD FIRST".into()) } else { Ok(()) }
    }

    /// Attaches what `change` lowers to; the panel stays as it was if anything refuses.
    fn attach_lowered(
        &mut self,
        what: &str,
        clean: bool,
        change: impl FnOnce(&mut Panel, u32) -> Result<Lowering, String>,
    ) -> Result<(), String> {
        self.ready()?;
        self.more_input(what); // a rewind lands before the change
        let mut panel = self.sources.panel.clone();
        let lowering = change(&mut panel, self.status.tick)?;
        if clean {
            // a file starts from nothing plugged, as under `emu run --source`
            let note = self.sources.panel.note();
            self.sim.set_source(SourceAttach { schedule: None, note })?;
            self.sim.event("source_unplug_dp1")?;
        }
        self.sim.set_source(SourceAttach { schedule: Some(lowering.schedule), note: panel.note() })?;
        self.sources.panel = panel;
        self.quiet = 0;
        self.sources.busy_until = self.status.tick.saturating_add(BUSY_TICKS);
        let notes = lowering.warnings.len();
        let tail = lowering.warnings.first().map_or_else(String::new, |w| match notes {
            1 => format!(" ({w})"),
            n => format!(" ({w}; {} more)", n - 1),
        });
        self.say(&format!("{what}{tail}"));
        self.source_line();
        Ok(())
    }

    /// Does a port verb of the source menu.
    ///
    /// # Errors
    /// A halted machine, a verb the port cannot take, or a schedule the guard refuses.
    pub fn source_verb(&mut self, port: &str, verb: &Verb) -> Result<(), String> {
        let what = match verb {
            Verb::Preset(id) => format!("{port} {id}"),
            v => format!("{port} {v:?}"),
        };
        let what = what.to_uppercase();
        self.attach_lowered(&what, false, |p, now| p.apply(port, verb, now))
    }

    /// Opens an `emu.source/1` file and replays its timeline from now.
    ///
    /// # Errors
    /// A file that cannot be read or is refused ([`Panel::open`]).
    pub fn open_source(&mut self, path: &Path) -> Result<(), String> {
        let show = path.file_name().map_or_else(String::new, |n| n.to_string_lossy().to_uppercase());
        let len = std::fs::metadata(path).map_err(|e| format!("{}: {e}", path.display()))?.len();
        if len > MAX_FILE {
            return Err(format!("{}: larger than {MAX_FILE} bytes", path.display()));
        }
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        self.attach_lowered(&format!("OPENED {show}"), true, |p, now| p.open(&text, now))
    }

    /// Posts a named event for the window itself. Before a plug or unplug an attached schedule goes (its level bytes
    /// would stay over the event's rows) and the port state follows the event. Where the source map says `direct_rows`
    /// the plug is a lowered schedule instead of the stock event.
    pub(crate) fn source_event(&mut self, name: &str) -> Result<(), String> {
        if !matches!(name, "source_plug_dp1" | "source_unplug_dp1") {
            return self.sim.event(name);
        }
        let mut panel = self.sources.panel.clone();
        let plug = panel.direct_plug(name, self.status.tick).transpose()?;
        if plug.is_none() {
            panel.direct(name);
        }
        self.sim.set_source(SourceAttach { schedule: None, note: panel.note() })?;
        if let Some(lowering) = plug {
            self.sim.set_source(SourceAttach { schedule: Some(lowering.schedule), note: panel.note() })?;
            self.sources.busy_until = self.status.tick.saturating_add(BUSY_TICKS);
        } else {
            self.sim.event(name)?;
        }
        self.sources.panel = panel;
        self.source_line();
        Ok(())
    }

    /// After a restore: the port state of the restored checkpoint.
    pub(crate) fn source_restored(&mut self) {
        if let Some(s) = self.sim.source() {
            self.sources.panel.restore(&s.note);
        }
    }
}
