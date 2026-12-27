//! The walk itself (`board_sam_menu_walk`): snapshots, one key action at a time, a signature of what was drawn to prune.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_machine::{Machine, RunEnd, Session, embedded};
use emu_testkit::repo_file;
use serde_json::json;
use std::cell::RefCell;
use std::collections::hash_map::DefaultHasher;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::hash::{Hash, Hasher};
use std::rc::Rc;

const BOARD: &str = "samsung-odyssey-g5";

/// Per-build addresses: the draw call and the mode word.
pub(crate) struct Build {
    draw: u32,
    mode: u32,
}
pub(crate) const B1005: Build = Build { draw: 0x2a_3ae4, mode: 0x4c_ebe4 };
pub(crate) const B1012: Build = Build { draw: 0x2a_4285, mode: 0x4d_1f44 };

/// One thing a user does: an event held for `hold` ticks, then released and left for 3000.
#[derive(Clone, Copy)]
struct Action {
    name: &'static str,
    event: &'static str,
    hold: u32,
}

const ACTIONS: [Action; 9] = [
    Action { name: "10", event: "key_press_code_10", hold: 500 },
    Action { name: "0c", event: "key_press_code_0c", hold: 500 },
    Action { name: "0f", event: "key_press_code_0f", hold: 500 },
    Action { name: "08", event: "key_press_code_08", hold: 500 },
    Action { name: "04", event: "key_press_code_04", hold: 500 },
    Action { name: "hold0f", event: "key_press_code_0f", hold: 8000 },
    Action { name: "80", event: "key_press_code_80", hold: 500 },
    Action { name: "unplug", event: "source_absent", hold: 0 },
    Action { name: "plug", event: "source_present", hold: 0 },
];

struct Walk {
    m: Machine,
    mode: u32,
    drawn: Rc<RefCell<DefaultHasher>>,
    seen: HashMap<u64, usize>,
    path: Vec<&'static str>,
    base: BTreeSet<(u32, bool, bool)>,
    found: BTreeMap<u32, String>,
    stops: BTreeMap<String, String>,
    states: usize,
    limit: usize,
    depth: usize,
}

impl Walk {
    fn run(&mut self, ticks: u32) -> Result<(), String> {
        let mut s = Session::attach(&mut self.m, false).map_err(|e| e.to_string())?;
        let end = s.run(&mut self.m, ticks);
        s.close(&mut self.m);
        match end.map_err(|e| e.to_string())? {
            RunEnd::Time => Ok(()),
            other @ RunEnd::Standby => Err(format!("{other:?}")),
        }
    }

    /// The press and the release are scheduled on virtual ticks, so the release arrives while the firmware is still
    /// busy-waiting for it (the input change waits for the key to be let go).
    fn act(&mut self, a: Action) -> Result<(), String> {
        let mut events = vec![json!({"at": {"ticks": 1}, "event": a.event})];
        // Always two entries: a snapshot restores only into a schedule at least as long as its cursor.
        events.push(json!({"at": {"ticks": 1 + a.hold.max(1)}, "event": "key_release_all"}));
        let text = json!({"schema": "emu.events/1", "events": events}).to_string();
        let board = self.m.board();
        let schedule = Schedule::parse(&text, &board.id, &board.events).map_err(|e| e.to_string())?;
        self.m.attach_events(&schedule).map_err(|e| e.to_string())?;
        self.run(a.hold + 3000)
    }

    /// Notes the registers the table did not list, under the path that first touched each.
    fn collect(&mut self) {
        for r in self.m.learned_rows() {
            let access = format!("{}{}", if r.read { "r" } else { "" }, if r.write { "w" } else { "" });
            if !self.base.contains(&(r.address, r.read, r.write)) {
                self.found.entry(r.address).or_insert_with(|| format!("{access}: {}", self.path.join(" ")));
            }
        }
    }

    fn signature(&mut self) -> u64 {
        let mut h = self.drawn.borrow().clone();
        self.m.read_memory(self.mode, 2).unwrap().hash(&mut h);
        h.finish()
    }

    fn expand(&mut self) {
        if self.path.len() >= self.depth || self.states >= self.limit {
            return;
        }
        self.states += 1;
        let here = self.m.snapshot();
        for a in ACTIONS {
            self.m.restore(&here).unwrap();
            *self.drawn.borrow_mut() = DefaultHasher::new();
            self.path.push(a.name);
            let result = self.act(a);
            self.collect();
            println!("act {} [{}]", self.states, self.path.join(" "));
            if let Err(e) = result {
                self.stops.entry(e).or_insert_with(|| self.path.join(" "));
            } else {
                let sig = self.signature();
                let at = self.path.len();
                if self.seen.get(&sig).is_none_or(|d| *d > at) {
                    self.seen.insert(sig, at);
                    self.expand();
                }
            }
            self.path.pop();
        }
    }
}

fn image(fragment: &str) -> Option<Vec<u8>> {
    let dir = repo_file("firmware-library/mstar/mst9u4/samsung-odyssey-g5-lc34g55t")?;
    let found = std::fs::read_dir(dir).ok()?.flatten().map(|e| e.path()).find(|p| {
        let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
        name.starts_with(fragment) && p.extension().is_some_and(|x| x == "bin")
    });
    if found.is_none() {
        eprintln!("skip: no image {fragment}");
    }
    emu_core::dump::read(found?).ok()
}

fn number(name: &str, default: usize) -> usize {
    std::env::var(name).ok().and_then(|v| v.parse().ok()).unwrap_or(default)
}

/// A machine at the first menu state (booted, source present), in learn mode over the board's table.
fn start(img: &[u8], build: &Build) -> Walk {
    let booted = cache::booted(img, BOARD, &BootTarget::MAIN_LOOP).unwrap().snapshot();
    let board = embedded(BOARD).unwrap();
    let table = board.load_table().unwrap();
    // A row in `learned_rows` beyond the ones at the start is one the table lacks.
    let mut m = Machine::with_board(img, table, true, board).unwrap();
    m.restore(&booted).unwrap();
    let base = m.learned_rows().iter().map(|r| (r.address, r.read, r.write)).collect();
    let drawn = Rc::new(RefCell::new(DefaultHasher::new()));
    let d = Rc::clone(&drawn);
    m.add_call_hook_ctx(build.draw, move |r, _pc, c| {
        let mut h = d.borrow_mut();
        r[3].hash(&mut *h);
        c.read(r[4], 24).unwrap_or_default().hash(&mut *h);
        c.read(r[6], 8).unwrap_or_default().hash(&mut *h);
        Ok(0)
    });
    let mut w = Walk {
        m,
        mode: build.mode,
        drawn,
        seen: HashMap::new(),
        path: Vec::new(),
        base,
        found: BTreeMap::new(),
        stops: BTreeMap::new(),
        states: 0,
        limit: number("SAM_WALK_STATES", 120),
        depth: number("SAM_WALK_DEPTH", 12),
    };
    w.m.post_event("source_present").unwrap();
    // The engine cycles modes 1, 0x1c and 4 on timers; keys open the guide from mode 4 (the no-signal box).
    for _ in 0..400 {
        w.run(500).unwrap();
        if w.m.read_memory(build.mode, 2).unwrap() == [4, 0] {
            return w;
        }
    }
    panic!("mode 4 not reached");
}

/// Fails on any register the table lacks. A stop is printed: a key that leaves the firmware
/// outside its main loop (an input without a signal parks it) is not a missing row, an unknown register cannot occur in learn
/// mode.
fn report(w: &Walk) {
    println!("states {} distinct {}", w.states, w.seen.len());
    for (a, path) in &w.found {
        println!("unlisted {a:#010x} first: {path}");
    }
    for (e, path) in &w.stops {
        println!("stop {e} first: {path}");
    }
    let new: Vec<_> = w.found.keys().map(|a| format!("{a:#010x}")).collect();
    assert!(new.is_empty(), "registers the table lacks: {new:?}");
}

fn step(w: &mut Walk, name: &str) -> Result<(), String> {
    let a = ACTIONS.into_iter().find(|a| a.name == name).unwrap();
    w.path.push(a.name);
    let result = w.act(a);
    w.collect();
    result
}

/// The walk from the state after the key path in `SAM_WALK_PREFIX` (comma separated action names; empty: from the start).
pub(crate) fn check(fragment: &str, build: &Build) {
    let Some(img) = image(fragment) else { return };
    let mut w = start(&img, build);
    let prefix = std::env::var("SAM_WALK_PREFIX").unwrap_or_default();
    let parked = prefix.split(',').filter(|k| !k.is_empty()).find_map(|k| step(&mut w, k).err());
    if let Some(e) = parked {
        w.stops.insert(e, w.path.join(" "));
    } else {
        w.depth += w.path.len();
        w.expand();
    }
    report(&w);
}

/// One fixed key path; returns the registers it reached that the table lacks.
pub(crate) fn path(fragment: &str, build: &Build, keys: &[&str]) -> Option<Vec<u32>> {
    let img = image(fragment)?;
    let mut w = start(&img, build);
    for k in keys {
        if let Err(e) = step(&mut w, k) {
            w.stops.insert(e, w.path.join(" "));
            break;
        }
    }
    report(&w);
    Some(w.found.keys().copied().collect())
}
