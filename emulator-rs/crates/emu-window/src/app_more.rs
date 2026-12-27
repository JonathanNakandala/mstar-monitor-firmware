//! The loop's part of the flight recorder and the saved states: the keys, the rolling checkpoints, the report written
//! at a halt, the numbered slots and the rewind. The machine side is behind [`Sim`]; the files are in [`crate::state`].

use crate::app::App;
use crate::sim::{Checkpoint, Painter, Sim, UNSUPPORTED};
use crate::state::{SLOTS, default_dir, shown};
use emu_osd::log::Entry;
use std::fmt::Write;
use std::path::{Path, PathBuf};

/// Ticks since the last checkpoint after which an input takes a fresh one first (so a rewind lands just before it).
const INPUT_GAP: u32 = 1000;

fn entry_line(e: &Entry) -> String {
    match e {
        // never the record bytes or the text: a report names what was drawn, not the vendor strings
        Entry::Draw(d) => format!("osd draw kind {} rect {:?} tick {}", d.kind, d.rect, d.tick),
        Entry::Present { rect, tick } => format!("osd present rect {rect:?} tick {tick}"),
        Entry::Clear { buffer, rect, tick, .. } => format!("osd clear buffer {buffer} rect {rect:?} tick {tick}"),
        Entry::Cell { writes, tick } => format!("osd cell {} stores tick {tick}", writes.len()),
        other => format!("osd {other:?}"),
    }
}

impl<S: Sim, P: Painter> App<S, P> {
    /// Files go to `dir` (must be under `.mstarfw` or the temp folder).
    ///
    /// # Errors
    /// A folder that is not.
    pub fn set_window_dir(&mut self, dir: PathBuf) -> Result<(), String> {
        self.sim_keys.set_dir(dir)
    }

    /// Files go to `.mstarfw/window/` above the working directory, if there is one; true if so.
    pub fn use_default_window_dir(&mut self) -> bool {
        default_dir().is_some_and(|d| self.sim_keys.set_dir(d).is_ok())
    }

    /// Ticks between automatic checkpoints (0: none; an emulator side that cannot checkpoint turns it off by itself).
    pub fn set_auto_checkpoints(&mut self, ticks: u32) {
        self.sim_keys.auto_every = ticks;
    }

    /// The save slot F5 and F9 use now.
    #[must_use]
    pub fn slot(&self) -> u8 {
        self.sim_keys.slot
    }

    /// Rolling checkpoints in memory now.
    #[must_use]
    pub fn checkpoints(&self) -> usize {
        self.sim_keys.auto.len()
    }

    /// The report the last halt (or the hotkey) wrote.
    #[must_use]
    pub fn report_file(&self) -> Option<&Path> {
        self.report.as_deref()
    }

    pub(crate) fn say(&mut self, what: &str) {
        self.sim_keys.note(format!("tick {}: {what}", self.status.tick));
        self.extra.notice = Some(what.to_owned());
        self.dirty = true;
    }

    pub(crate) fn pick_slot(&mut self, by: i8) {
        let n = i16::from(self.sim_keys.slot) + i16::from(by);
        self.sim_keys.slot = n.clamp(1, i16::from(SLOTS)) as u8;
        self.extra.slot = Some(self.sim_keys.slot);
        self.say(&format!("SLOT {}", self.sim_keys.slot));
    }

    /// Notes an input about to be posted, and takes a checkpoint first if the last one is old.
    pub(crate) fn more_input(&mut self, what: &str) {
        self.sim_keys.note(format!("tick {}: input {what}", self.status.tick));
        if self.sim_keys.older_than(self.status.tick, INPUT_GAP) {
            self.checkpoint(true);
        }
    }

    /// After a run: notes the log entries and takes the rolling checkpoint if one is due.
    pub(crate) fn more_after_run(&mut self, entries: &[Entry]) {
        for e in entries.iter().rev().take(40).rev() {
            self.sim_keys.note(entry_line(e));
        }
        if self.sim_keys.due(self.status.tick) {
            self.checkpoint(false);
        }
    }

    fn checkpoint(&mut self, before_input: bool) {
        match self.sim.checkpoint() {
            Ok(c) => self.sim_keys.push_auto(c, before_input),
            Err(_) => self.sim_keys.auto_every = 0, // this side cannot: stop asking
        }
    }

    /// The machine stopped for `why`: writes the report, and the newest checkpoint as a state to replay from.
    pub(crate) fn more_halt(&mut self, why: &str) {
        self.sim_keys.note(format!("tick {}: HALT {why}", self.status.tick));
        self.write_report(why);
    }

    pub(crate) fn write_report(&mut self, why: &str) {
        let mut text = format!("emu flight recorder report\nrun: {}\ntick {}\n", self.sim.identity(), self.status.tick);
        text.push_str(
            &self.sim.report(why).unwrap_or_else(|| format!("reason: {why}\n(no machine report: {UNSUPPORTED})\n")),
        );
        if let Some(c) = self.sim_keys.auto.back().map(|(c, _)| c.clone()) {
            match self.sim.export(&c).and_then(|b| self.sim_keys.write_halt_state(&self.sim.identity(), &b)) {
                Ok(p) => {
                    let _ = writeln!(text, "state before this (tick {}): {}", c.tick, p.display());
                    let _ = writeln!(text, "replay: emu restore FLASH_IMAGE {} --steps N", p.display());
                }
                Err(e) => {
                    let _ = writeln!(text, "no state written: {e}");
                }
            }
        }
        let _ = writeln!(text, "\nthe loop's log, oldest first:");
        self.sim_keys.recent().for_each(|l| {
            let _ = writeln!(text, "  {l}");
        });
        match self.sim_keys.write_next("report", "txt", text.as_bytes()) {
            Ok(p) => {
                self.extra.report = Some(shown(&p));
                self.report = Some(p);
                self.dirty = true;
            }
            Err(e) => self.say(&format!("NO REPORT: {e}")),
        }
    }

    pub(crate) fn save_slot(&mut self) {
        if self.extra.halted.is_some() {
            return self.say("HALTED: REWIND OR LOAD FIRST");
        }
        let n = self.sim_keys.slot;
        let r = self.sim.checkpoint().and_then(|c| self.sim.export(&c)).and_then(|b| {
            let id = self.sim.identity();
            self.sim_keys.write_state(&id, &format!("slot{n}.emst"), &b)
        });
        match r {
            Ok(p) => self.say(&format!("SAVED SLOT {n} {}", shown(&p))),
            Err(e) => self.say(&format!("SAVE FAILED: {e}")),
        }
    }

    pub(crate) fn load_slot(&mut self) {
        let n = self.sim_keys.slot;
        let Some(path) = self.sim_keys.slot_path(&self.sim.identity(), n) else {
            return self.say("NO .MSTARFW FOLDER");
        };
        let loaded = emu_core::dump::read(&path)
            .map_err(|_| format!("NOTHING IN SLOT {n}"))
            .and_then(|b| self.sim.import(&b).map_err(|e| format!("LOAD REFUSED: {e}")))
            .and_then(|c| self.restore(&c, true));
        match loaded {
            Ok(()) => self.say(&format!("LOADED SLOT {n}")),
            Err(e) => self.say(&e),
        }
    }

    pub(crate) fn rewind(&mut self) {
        let Some(c) = self.sim_keys.pop_auto() else { return self.say("NOTHING TO REWIND") };
        match self.restore(&c, false) {
            Ok(()) => self.say(&format!("REWOUND TO TICK {} ({} LEFT)", c.tick, self.sim_keys.auto.len())),
            Err(e) => self.say(&format!("REWIND FAILED: {e}")),
        }
    }

    /// Puts `c` back: the machine, the log and the picture; held keys go up and a halt is cleared. A state from a file
    /// (`from_file`) brings its own log, so the rolling checkpoints (prefixes of the old log) are dropped.
    pub(crate) fn restore(&mut self, c: &Checkpoint, from_file: bool) -> Result<(), String> {
        let entries = self.sim.rewind(c)?;
        self.source_restored();
        self.painter.reset();
        self.painter.paint(&entries);
        self.osd = self.view.compose(self.painter.canvas());
        (self.held, self.extra.halted, self.extra.report) = (None, None, None);
        self.queue.clear();
        if from_file {
            self.sim_keys.auto.clear();
        }
        self.sim.release()?;
        self.quiet = 0;
        self.sim_keys.hold = true;
        let ran = self.advance(1);
        self.sim_keys.hold = false;
        ran?;
        self.sim_keys.mark(self.status.tick);
        self.dirty = true;
        Ok(())
    }
}
