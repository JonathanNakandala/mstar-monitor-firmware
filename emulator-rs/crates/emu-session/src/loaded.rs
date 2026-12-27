//! A loaded machine and the operations that run it: time, keys, events, state and markers.

use crate::capture::Capture;
use crate::hooks::Hooks;
use crate::proto::{Args, Failure, Reply};
use crate::trace::Ring;
use crate::watch::Watches;
use emu_core::EmuError;
use emu_keys::{Cmd, Driver, Observed, Probe, Record};
use emu_machine::events::Schedule;
use emu_machine::statefile;
use emu_machine::{Machine, OsdStart};
use serde_json::{Value, json};
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

/// The most ticks one `run` may ask for (2000 instructions each).
pub const MAX_TICKS: u32 = 1_000_000;
/// The most instructions one `run` may ask for.
pub const MAX_INSNS: u64 = 1_000_000_000;
/// Marks kept (the oldest are dropped).
const MAX_MARKS: usize = 256;
/// Marks `state` lists.
const SHOWN_MARKS: usize = 16;

/// A state kept in memory.
pub(crate) struct Slot {
    pub data: Vec<u8>,
    /// The schedule attached then: `data` holds only its cursors.
    pub schedule: Option<Schedule>,
    pub osd_len: usize,
    pub marks: usize,
}

/// One session: the machine and everything a request can reach.
pub struct Loaded {
    pub(crate) m: Machine,
    pub(crate) flash: Vec<u8>,
    pub(crate) image: [u8; 32],
    pub(crate) driver: Driver,
    pub(crate) probe: Probe,
    pub(crate) capture: Option<Capture>,
    pub(crate) lang: usize,
    pub(crate) marks: Vec<(String, Record)>,
    pub(crate) slots: BTreeMap<String, Slot>,
    pub(crate) halted: Option<String>,
    pub(crate) ring: Rc<RefCell<Ring>>,
    pub(crate) hooks: Hooks,
    pub(crate) watches: Watches,
    pub(crate) hosts: crate::host::Presented,
    /// The `osd_start` quirk applied at load.
    quirk: Option<String>,
}

/// The record as JSON (unknown fields are null).
#[must_use]
pub(crate) fn record_json(r: &Record) -> Value {
    json!({"tick": r.tick, "icount": r.icount, "key": r.key, "ui": r.ui, "menu": r.menu, "page": r.page, "focus": r.focus})
}

impl Loaded {
    /// Wraps a booted machine.
    #[must_use]
    pub fn new(
        m: Machine,
        flash: Vec<u8>,
        driver: Driver,
        probe: Probe,
        capture: Option<Capture>,
        lang: usize,
    ) -> Self {
        let image = statefile::sha256(&flash);
        Self {
            m,
            flash,
            image,
            driver,
            probe,
            capture,
            lang,
            marks: Vec::new(),
            slots: BTreeMap::new(),
            halted: None,
            ring: Rc::default(),
            hooks: Hooks::default(),
            watches: Watches::default(),
            hosts: crate::host::Presented::default(),
            quirk: None,
        }
    }

    /// True once the DMA engine reads only the partitions `flash` opens (armed by the first `write_mem`).
    #[must_use]
    pub fn flash_dma_guarded(&self) -> bool {
        self.m.flash_dma_guarded()
    }

    /// The addresses where the session holds a hook (none while no break, counter or `run_until` is active).
    #[must_use]
    pub fn session_hook_addresses(&self) -> Vec<u32> {
        self.hooks.addresses()
    }

    pub(crate) fn fault(&mut self, e: &EmuError) -> Failure {
        if matches!(e, EmuError::InvalidArgument(_)) {
            return Failure::bad(e.to_string());
        }
        self.halted = Some(e.to_string());
        self.ring.borrow_mut().push("halt", json!({"message": e.to_string(), "icount": self.m.cpu.icount}));
        Failure::new("emulator", format!("{e} (the machine stopped; report shows where, restore or load to go on)"))
    }

    pub(crate) fn live(&self) -> Result<(), Failure> {
        match &self.halted {
            Some(why) => Err(Failure::new("halted", format!("the machine stopped: {why}"))),
            None => Ok(()),
        }
    }

    pub(crate) fn record(&mut self) -> Result<Record, Failure> {
        self.driver.record(&mut self.m).map_err(|e| Failure::new("emulator", e.to_string()))
    }

    /// Takes the watch hits made since the last look into the ring; the watches with `stop` that reported.
    pub(crate) fn look(&mut self) -> Vec<u32> {
        if self.capture.as_mut().is_some_and(|c| c.absorb(&mut self.m)) {
            return Vec::new();
        }
        let mut ring = self.ring.borrow_mut();
        self.watches.collect(&mut self.m, &mut ring)
    }

    pub(crate) fn drive(&mut self, cmds: &[Cmd]) -> Result<Vec<String>, Failure> {
        self.live()?;
        self.hooks.arm(self.m.cpu.pc);
        let ring = Rc::clone(&self.ring);
        let (mut posted, mut marks) = (Vec::new(), Vec::new());
        let mut failed = None;
        for cmd in cmds {
            let go = self.driver.exec(&mut self.m, cmd, &mut |o| match o {
                Observed::Posted(n) => {
                    ring.borrow_mut().push("posted", json!({"name": n}));
                    posted.push(n.to_owned());
                }
                Observed::Mark(l, r) => marks.push((l.to_owned(), r.clone())),
                _ => {}
            });
            if let Err(e) = go {
                failed = Some(e);
                break;
            }
        }
        for (label, rec) in marks {
            self.note_mark(label, rec);
        }
        self.look();
        match failed {
            Some(e) => Err(self.fault(&e)),
            None => Ok(posted),
        }
    }

    /// The `osd_start` quirk: wait, then each key down for the hold and up for the gap. Key events only.
    pub(crate) fn start_keys(&mut self, id: String, start: &OsdStart) -> Result<(), Failure> {
        let mut cmds = vec![Cmd::Wait(start.settle_ticks)];
        for key in &start.keys {
            cmds.extend([
                Cmd::Press(key.clone()),
                Cmd::Wait(start.hold_ticks),
                Cmd::Event("key_release_all".into()),
                Cmd::Wait(start.gap_ticks),
            ]);
        }
        self.drive(&cmds)?;
        self.quirk = Some(id);
        Ok(())
    }

    fn note_mark(&mut self, label: String, rec: Record) {
        if let Some(c) = &self.capture {
            c.mark(&label, self.m.now().unwrap_or(0), rec.ui, rec.focus);
        }
        self.ring.borrow_mut().push("mark", json!({"label": label, "ui": rec.ui, "focus": rec.focus}));
        self.marks.push((label, rec));
        if self.marks.len() > MAX_MARKS {
            self.marks.remove(0);
        }
    }

    fn done(&mut self, posted: &[String]) -> Reply {
        Ok(json!({"record": record_json(&self.record()?), "posted": posted}))
    }

    /// `run`: `ticks` of virtual time or `instructions`.
    pub fn run(&mut self, a: &Args) -> Reply {
        match (a.opt_u32("ticks")?, a.opt_u32("instructions")?) {
            (Some(t), None) if (1..=MAX_TICKS).contains(&t) => {
                let posted = self.drive(&[Cmd::Wait(t)])?;
                self.done(&posted)
            }
            (None, Some(n)) if n >= 1 && u64::from(n) <= MAX_INSNS => {
                self.live()?;
                self.hooks.arm(self.m.cpu.pc);
                let stepped = self.m.step(u64::from(n));
                self.look();
                if let Err(e) = stepped {
                    return Err(self.fault(&e));
                }
                self.done(&[])
            }
            _ => Err(Failure::bad(format!(
                "run: exactly one of ticks (1 to {MAX_TICKS}) or instructions (1 to {MAX_INSNS})"
            ))),
        }
    }

    /// `key`: `down`, `up` or `tap` (hold and gap in ticks).
    pub fn key(&mut self, a: &Args) -> Reply {
        let key = a.str("key");
        let cmds = match a.str("action")? {
            "down" => vec![Cmd::Press(key?.to_owned())],
            "up" => vec![Cmd::Event("key_release_all".into())],
            "tap" => vec![Cmd::Tap {
                key: key?.to_owned(),
                hold: a.opt_u32("hold")?.unwrap_or(emu_keys::script::HOLD),
                gap: a.opt_u32("gap")?.unwrap_or(emu_keys::script::GAP),
            }],
            o => return Err(Failure::bad(format!("action: {o:?} is not down, up or tap"))),
        };
        if let [Cmd::Tap { hold, gap, .. }] = cmds.as_slice()
            && u64::from(*hold) + u64::from(*gap) > u64::from(MAX_TICKS)
        {
            return Err(Failure::bad(format!("hold and gap together are at most {MAX_TICKS} ticks")));
        }
        let posted = self.drive(&cmds)?;
        self.done(&posted)
    }

    /// `event`: posts one event of the board by name.
    pub fn event(&mut self, a: &Args) -> Reply {
        let posted = self.drive(&[Cmd::Event(a.str("name")?.to_owned())])?;
        self.done(&posted)
    }

    /// `mark`: a labelled point in the record and the OSD log.
    pub fn mark(&mut self, a: &Args) -> Reply {
        let label = a.str("label")?;
        if label.len() > 80 {
            return Err(Failure::bad("label: at most 80 bytes"));
        }
        let rec = self.record()?;
        self.note_mark(label.to_owned(), rec.clone());
        Ok(json!({"record": record_json(&rec), "marks": self.marks.len()}))
    }

    /// `state`: the record, the last markers, the OSD record count and whether the machine has stopped.
    pub fn state(&mut self) -> Reply {
        let rec = self.record()?;
        let skip = self.marks.len().saturating_sub(SHOWN_MARKS);
        let marks: Vec<Value> = self
            .marks
            .iter()
            .skip(skip)
            .map(|(l, r)| json!({"label": l, "tick": r.tick, "ui": r.ui, "focus": r.focus}))
            .collect();
        Ok(json!({
            "record": record_json(&rec),
            "marks": marks,
            "marks_total": self.marks.len(),
            "osd_records": self.capture.as_ref().map(Capture::len),
            "halted": self.halted,
            "probe": {"ui_state": self.probe.ui_state, "page_var": self.probe.page_var, "focus_word": self.probe.focus_word},
        }))
    }

    /// The `load` result.
    pub fn info(&mut self) -> Reply {
        let rec = self.record()?;
        let b = self.m.board();
        let keys: Vec<&str> = b.events.names().into_iter().filter_map(|n| n.strip_prefix("key_press_")).collect();
        let events: Vec<&str> = b.events.names().into_iter().filter(|n| !n.starts_with("key_press_")).collect();
        let mut reply = json!({
            "board": b.id,
            "phase": self.m.phase().name(),
            "main_loop": b.hooks.main_loop,
            "keys": keys,
            "events": events,
            "osd": self.capture.as_ref().map(Capture::family),
            "record": record_json(&rec),
        });
        if let (Some(q), Some(o)) = (&self.quirk, reply.as_object_mut()) {
            let what = "WORKAROUND: start-up key presses reload the menu layout";
            o.insert("quirk".into(), json!({"id": q, "what": what}));
        }
        Ok(reply)
    }
}
