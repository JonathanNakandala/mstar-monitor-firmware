//! The flight recorder and the saved states on the real emulator side: [`EmuSim`] keeps checkpoints of the machine
//! and of the OSD log, writes and reads the checked state files, and builds the machine's part of the halt report.

use crate::sim::{Checkpoint, EmuSim};
use crate::source_attach::{SourceAttach, attach};
use emu_machine::statefile;
use emu_osd::log::{Entry, from_json, to_json};

/// Blocks the recorder keeps when it is switched on.
pub(crate) const RECORDER_BLOCKS: usize = 4096;

impl EmuSim {
    /// Takes the image's SHA-256 (the state files and reports name it; a state is refused on another image).
    pub fn set_image(&mut self, flash: &[u8]) {
        self.image = statefile::sha256(flash);
    }

    /// Switches the flight recorder on or off ([`RECORDER_BLOCKS`] blocks). A pass of the run loop then does one more store.
    pub fn record(&mut self, on: bool) {
        self.machine.record_blocks(if on { RECORDER_BLOCKS } else { 0 });
    }

    pub(crate) fn identity_text(&self) -> String {
        format!("{}-{}", self.machine.board().id, &statefile::hex(&self.image)[..8])
    }

    pub(crate) fn make_checkpoint(&mut self) -> Checkpoint {
        let tick = self.driver_tick();
        self.drain_cell(tick); // stores a key press made before the next run belong to this state
        Checkpoint {
            tick,
            key_down: self.key_down,
            icount: self.machine.cpu.icount,
            data: self.machine.snapshot(),
            log_len: self.log.len(),
            log: None,
            source: self.source.clone(),
            layers: self.engine.as_ref().map(|e| std::rc::Rc::new(e.layers().clone())),
        }
    }

    /// Makes the machine's attached schedule the one of `s`. Without one, an attached schedule is taken off.
    pub(crate) fn apply_source(&mut self, s: &SourceAttach) -> Result<(), String> {
        if let Some(doc) = &s.schedule {
            return attach(&mut self.machine, doc);
        }
        if self.source.schedule.is_some() {
            self.machine.detach_events();
        }
        Ok(())
    }

    pub(crate) fn put_back(&mut self, c: &Checkpoint) -> Result<Vec<Entry>, String> {
        // a snapshot taken with a schedule attached restores only under the same schedule
        let scheduled = self.source.schedule.is_some() || c.source.schedule.is_some();
        let before = scheduled.then(|| (self.source.clone(), self.machine.snapshot()));
        self.apply_source(&c.source)?;
        let restored = self.machine.restore(&c.data).map_err(|e| e.to_string());
        if let Err(e) = restored {
            if let Some((old, snapshot)) = before {
                self.source.schedule.clone_from(&c.source.schedule);
                self.apply_source(&old)?;
                self.machine.restore(&snapshot).map_err(|e| e.to_string())?;
                self.source = old;
            }
            return Err(e);
        }
        self.source = c.source.clone();
        if let Some(e) = &mut self.engine {
            e.note_writes(&mut self.machine); // stores of the run that was rewound away leave the watch log
            if let Some(l) = &c.layers {
                e.set_layers((**l).clone());
            }
            self.engine_changed = true;
        }
        self.key_down = c.key_down;
        match &c.log {
            Some(entries) => self.log.replace(entries.clone()),
            None => self.log.truncate(c.log_len),
        }
        self.seen = self.log.len();
        if self.cell {
            self.machine.clear_watch_hits(); // stores of the run that was rewound away
        }
        let all = self.log.entries();
        self.last_ui =
            all.iter().rev().find_map(|e| if let Entry::Mark { ui, .. } = e { Some(*ui) } else { None }).flatten();
        Ok(all)
    }

    pub(crate) fn to_state_file(&self, c: &Checkpoint) -> Vec<u8> {
        let all = c.log.clone().unwrap_or_else(|| self.log.entries().into_iter().take(c.log_len).collect());
        let mut side = to_json(&self.machine.board().id, &all, true);
        side["source"] = c.source.to_json();
        let extra = side.to_string();
        statefile::encode(&c.data, &self.machine.board().id, &self.image, c.icount, extra.as_bytes())
    }

    pub(crate) fn read_state_file(&self, data: &[u8]) -> Result<Checkpoint, String> {
        let (snapshot, extra) = statefile::decode(data, &self.machine.board().id, &self.image)?;
        let json: serde_json::Value = serde_json::from_slice(extra).map_err(|e| format!("side-car: {e}"))?;
        let log = from_json(&json)?;
        let icount = statefile::info(data)?.icount;
        let source = SourceAttach::from_side_car(&json);
        Ok(Checkpoint {
            tick: 0,
            key_down: false,
            icount,
            data: snapshot.to_vec(),
            log_len: log.len(),
            log: Some(log),
            source,
            layers: None,
        })
    }

    pub(crate) fn machine_report(&mut self, why: &str) -> String {
        crate::report::build(&self.machine, why, &self.image)
    }
}
