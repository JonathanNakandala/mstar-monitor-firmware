//! The operations that read the machine or hand it a timeline: `mem`, `regs`, `events`, `source`, `osd`, `report`.

use crate::loaded::{Loaded, record_json};
use crate::policy::{Scratch, check_read, ensure_ignored};
use crate::proto::{Args, Failure, Reply, hex};
use emu_machine::events::Schedule;
use emu_source::{Action, SourceFile, lower_events};
use emu_window::side::source_map;
use serde_json::json;

impl Loaded {
    /// `mem`: `address` and `length`; refused outside RAM (see `policy`).
    pub fn mem(&mut self, a: &Args) -> Reply {
        let (address, length) = (a.u32("address")?, a.u32("length")? as usize);
        check_read(address, length, self.m.xip())?;
        let bytes = self.m.read_memory(address, length).map_err(|e| Failure::new("emulator", e.to_string()))?;
        Ok(json!({"address": address, "length": length, "hex": hex(&bytes)}))
    }

    /// `eeprom`: writes the content of the emulated settings EEPROM to `path` (below the scratch directory).
    pub fn eeprom(&mut self, a: &Args, scratch: &Scratch) -> Reply {
        ensure_ignored(scratch)?;
        let path = scratch.resolve(a.str("path")?, true).map_err(|e| Failure::new("refused", e.to_string()))?;
        let data = self.m.eeprom_data().ok_or_else(|| Failure::bad("no EEPROM is attached"))?;
        std::fs::write(&path, &data).map_err(|e| Failure::new("io", e.to_string()))?;
        Ok(json!({"bytes": data.len()}))
    }

    /// `regs`: the CPU registers (the hardware register file is refused whole, see `policy`).
    pub fn regs(&mut self) -> Reply {
        let c = &self.m.cpu;
        Ok(json!({"pc": c.pc, "icount": c.icount, "r": c.r.to_vec(), "phase": self.m.phase().name()}))
    }

    /// Attaches a schedule and checks its `rows` against the refused spans: `lowered` (rows the source lowering computed)
    /// also accepts the reviewed `source-lowered-latch` rows, a schedule the request wrote itself does not.
    fn attach(&mut self, schedule: &str, lowered: bool) -> Result<usize, Failure> {
        let b = self.m.board();
        let parsed = Schedule::parse(schedule, &b.id, &b.events).map_err(|e| Failure::bad(e.to_string()))?;
        let checked = if lowered {
            emu_machine::events::check_lowered_schedule(&b.id, &parsed)
        } else {
            emu_machine::events::check_schedule(&b.id, &parsed)
        };
        checked.map_err(|e| Failure::new("refused", e.to_string()))?;
        let n = parsed.entries().len();
        self.m.attach_events(&parsed).map_err(|e| Failure::bad(e.to_string()))?;
        Ok(n)
    }

    /// `events`: an inline `emu.events/1` document, attached now (its counts run from now).
    pub fn events(&mut self, a: &Args) -> Reply {
        self.live()?;
        let n = self.attach(&a.value("schedule")?.to_string(), false)?;
        Ok(json!({"entries": n, "record": record_json(&self.record()?)}))
    }

    /// `source`: an inline `emu.source/1` document, lowered to events for the board and attached now. The host verbs
    /// (`host_read`, `edid_change`, `ddc`) are not served (phase 2) and refuse the whole file.
    pub fn source(&mut self, a: &Args) -> Reply {
        self.live()?;
        let file = SourceFile::parse(&a.value("file")?.to_string()).map_err(|e| Failure::bad(e.to_string()))?;
        if file.board != self.m.board().id {
            return Err(Failure::bad(format!("the file is for {}, the machine is {}", file.board, self.m.board().id)));
        }
        if let Some(e) = file
            .timeline
            .resolved()
            .iter()
            .find(|e| matches!(e.action, Action::HostRead { .. } | Action::EdidChange { .. } | Action::Ddc { .. }))
        {
            return Err(Failure::bad(format!("$.timeline[{}]: host verbs are not served in phase 1", e.index)));
        }
        let map = source_map(self.m.board())
            .map_err(Failure::bad)?
            .ok_or_else(|| Failure::bad(self.m.board().not_yet("source map", "sources.json")))?;
        let lowered = lower_events(&file, &map).map_err(|e| Failure::bad(e.to_string()))?;
        let n = self.attach(&lowered.events_json(&map.board), true)?;
        Ok(json!({"entries": n, "warnings": lowered.warnings, "record": record_json(&self.record()?)}))
    }

    /// `osd`: the picture the log gives now, its digest, and with `png` a file under the scratch directory.
    pub fn osd(&mut self, a: &Args, scratch: &Scratch) -> Reply {
        let png = a.opt_str("png")?;
        let path = match png {
            Some(p) => {
                ensure_ignored(scratch)?;
                Some(scratch.resolve(p, true)?)
            }
            None => None,
        };
        let rec = self.record()?;
        let (flash, lang) = (&self.flash, self.lang);
        let Some(c) = self.capture.as_mut() else {
            return Err(Failure::new("unsupported", "the board has no OSD map (or load had osd off)"));
        };
        let p = c.picture(flash, (rec.tick, rec.ui, rec.focus), lang, path.as_deref())?;
        let mut out = json!({
            "family": c.family(), "records": c.len(), "draws": c.draws(), "digest": p.digest,
            "width": p.size.0, "height": p.size.1, "png": path.as_deref().map(|p| scratch.shown(p)),
            "box": p.drawn.map(|(x0, y0, x1, y1)| json!({"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})),
        });
        if let Some(fields) = out.as_object_mut().filter(|_| p.gradients > 0) {
            fields.insert("gradients".into(), json!({"count": p.gradients, "approximate": true}));
        }
        Ok(out)
    }

    /// `report`: the flight-recorder text of the machine as it stands (also after it stopped). The image hash and the build
    /// id lines are left out so the text is the same on every build.
    pub fn report(&mut self, a: &Args) -> Reply {
        let why =
            a.opt_str("why")?.map_or_else(|| self.halted.clone().unwrap_or_else(|| "requested".into()), str::to_owned);
        let text = emu_window::report::build(&self.m, &why, &self.image);
        let kept: Vec<&str> =
            text.lines().filter(|l| !l.starts_with("image sha256:") && !l.starts_with("build id:")).collect();
        Ok(json!({"text": kept.join("\n"), "halted": self.halted}))
    }
}
