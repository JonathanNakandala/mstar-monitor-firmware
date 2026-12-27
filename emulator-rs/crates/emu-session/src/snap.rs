//! `snapshot` and `restore`: states in memory by name (at most [`MAX_SLOTS`]), and checked state files (`EMSTATE1`) below
//! the scratch directory. A restore of a named state puts the marks and the OSD log back and the ticks go on from the state's own
//! count; a state file has no OSD log (it restarts empty) and its ticks count from the restore. Both keep the attached event
//! schedule (the file in its side-car), since a snapshot holds only its cursors.

use crate::capture::Capture;
use crate::loaded::{Loaded, Slot, record_json};
use crate::policy::{Scratch, ensure_ignored};
use crate::proto::{Args, Failure, Reply};
use emu_keys::Driver;
use emu_machine::events::{Schedule, check_lowered_schedule};
use emu_machine::statefile;
use emu_window::source_attach::SourceAttach;
use serde_json::json;

/// States kept in memory.
pub(crate) const MAX_SLOTS: usize = 8;

fn name_ok(n: &str) -> bool {
    (1..=32).contains(&n.len())
        && n.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
}

impl Loaded {
    /// `snapshot`: `name` (lowercase letters, digits, `_`, `-`), and optionally `path` for a state file below the scratch
    /// directory.
    pub fn snapshot(&mut self, a: &Args, scratch: &Scratch) -> Reply {
        let name = a.str("name")?;
        if !name_ok(name) {
            return Err(Failure::bad("name: 1 to 32 of a-z 0-9 _ -"));
        }
        if !self.slots.contains_key(name) && self.slots.len() >= MAX_SLOTS {
            return Err(Failure::bad(format!("{MAX_SLOTS} states are kept at most: reuse a name")));
        }
        let path = match a.opt_str("path")? {
            Some(p) => {
                ensure_ignored(scratch)?;
                Some(scratch.resolve(p, true)?)
            }
            None => None,
        };
        let data = self.m.snapshot();
        let schedule = self.m.attached_schedule();
        let icount = self.m.cpu.icount;
        if let Some(p) = &path {
            // the side-car the window and `emu restore` read
            let source = SourceAttach { schedule: schedule.as_ref().map(Schedule::to_json), note: String::new() };
            let side = json!({"source": source.to_json()}).to_string();
            let file = statefile::encode(&data, &self.m.board().id, &self.image, icount, side.as_bytes());
            std::fs::write(p, file).map_err(|e| Failure::new("io", format!("{}: {e}", p.display())))?;
        }
        let bytes = data.len();
        let osd_len = self.capture.as_ref().map_or(0, Capture::len);
        self.slots.insert(name.to_owned(), Slot { data, schedule, osd_len, marks: self.marks.len() });
        Ok(json!({"name": name, "bytes": bytes, "icount": icount, "path": path.as_deref().map(|p| scratch.shown(p))}))
    }

    /// The schedule a state file's side-car names, checked against the refused spans again.
    fn schedule_of(&self, side: &[u8]) -> Result<Option<Schedule>, Failure> {
        if side.is_empty() {
            return Ok(None);
        }
        let bad = |e: String| Failure::bad(format!("state file side-car: {e}"));
        let side: serde_json::Value = serde_json::from_slice(side).map_err(|e| bad(e.to_string()))?;
        let Some(doc) = SourceAttach::from_side_car(&side).schedule else { return Ok(None) };
        let b = self.m.board();
        let parsed = Schedule::parse(&doc, &b.id, &b.events).map_err(|e| bad(e.to_string()))?;
        check_lowered_schedule(&b.id, &parsed).map_err(|e| bad(e.to_string()))?;
        Ok(Some(parsed))
    }

    /// `restore`: one of `name` (a state in memory) or `path` (a state file below the scratch directory).
    pub fn restore(&mut self, a: &Args, scratch: &Scratch) -> Reply {
        let (data, schedule, osd_len, marks, from_file) = match (a.opt_str("name")?, a.opt_str("path")?) {
            (Some(n), None) => {
                let s = self.slots.get(n).ok_or_else(|| Failure::bad(format!("no state named {n:?}")))?;
                (s.data.clone(), s.schedule.clone(), s.osd_len, s.marks, false)
            }
            (None, Some(p)) => {
                let file = emu_core::dump::read(scratch.resolve(p, false)?)
                    .map_err(|e| Failure::new("io", format!("{p}: {e}")))?;
                let (snap, side) = statefile::decode(&file, &self.m.board().id, &self.image).map_err(Failure::bad)?;
                (snap.to_vec(), self.schedule_of(side)?, 0, 0, true)
            }
            _ => return Err(Failure::bad("restore: exactly one of name or path")),
        };
        self.m.restore_with_schedule(&data, schedule.as_ref()).map_err(|e| Failure::bad(format!("restore: {e}")))?;
        if let Some(c) = &mut self.capture {
            c.truncate(osd_len);
        }
        self.marks.truncate(marks);
        self.halted = None;
        // Nothing from the discarded timeline stays: the trace ring and the change watches start from the restored state.
        self.ring.borrow_mut().clear();
        self.watches.resync(&mut self.m);
        if from_file {
            // The time base of a state from another run is unknown: ticks count from here.
            let key = self.m.key();
            self.driver.close(&mut self.m);
            self.driver = Driver::start(&mut self.m, self.probe.clone(), 250)
                .map_err(|e| Failure::new("emulator", e.to_string()))?;
            self.m.set_key(key);
        }
        Ok(json!({"record": record_json(&self.record()?)}))
    }
}
