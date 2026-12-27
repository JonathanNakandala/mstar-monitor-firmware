//! The flight recorder, the save slots and the rewind through the loop's own traits: a fake board that can checkpoint
//! and halt on demand, a folder under the temp directory standing in for `.mstarfw/window`. No display, no firmware.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{DELL_EVENTS, Fills, view};
use emu_osd::log::{Draw, Entry};
use emu_osd::render::Canvas;
use emu_window::app::App;
use emu_window::help::LOOP_KEYS;
use emu_window::input::{Input, Key};
use emu_window::sim::{Batch, Checkpoint, Sim, Status};
use std::path::PathBuf;

/// A board whose whole state is `tick` and `presses`; it halts when `halt_at` ticks have passed.
struct Board {
    tick: u32,
    presses: u32,
    halt_at: Option<u32>,
    id: &'static str,
}

impl Sim for Board {
    fn events(&self) -> Vec<String> {
        DELL_EVENTS.iter().map(|s| (*s).to_owned()).collect()
    }
    fn press(&mut self, _: &str) -> Result<(), String> {
        self.presses += 1;
        Ok(())
    }
    fn release(&mut self) -> Result<(), String> {
        Ok(())
    }
    fn event(&mut self, _: &str) -> Result<(), String> {
        Ok(())
    }
    fn run(&mut self, ticks: u32) -> Result<Batch, String> {
        self.tick += ticks;
        if self.halt_at.is_some_and(|h| self.tick >= h) {
            return Err("unknown register 0xA02E6055".into());
        }
        let rec = vec![1, 2, 3, 4];
        let draw = Draw { kind: 6, rect: [0, 0, 8, 4], rec, dc: 0, tick: self.tick, text: Some("SECRETTEXT".into()) };
        let status = Status { tick: self.tick, ui: Some(0x18), menu: None, focus: None };
        Ok(Batch { entries: vec![Entry::Draw(draw)], status })
    }
    fn identity(&self) -> String {
        self.id.to_owned()
    }
    fn checkpoint(&mut self) -> Result<Checkpoint, String> {
        let data = [self.tick.to_le_bytes(), self.presses.to_le_bytes()].concat();
        Ok(Checkpoint { tick: self.tick, data, ..Checkpoint::default() })
    }
    fn rewind(&mut self, c: &Checkpoint) -> Result<Vec<Entry>, String> {
        let w = |i: usize| u32::from_le_bytes(c.data[i..i + 4].try_into().unwrap());
        (self.tick, self.presses, self.halt_at) = (w(0), w(4), None);
        Ok(Vec::new())
    }
    fn export(&self, c: &Checkpoint) -> Result<Vec<u8>, String> {
        Ok([b"FAKE".as_slice(), self.id.as_bytes(), b":", &c.data].concat())
    }
    fn import(&self, d: &[u8]) -> Result<Checkpoint, String> {
        let body = d.strip_prefix(b"FAKE".as_slice()).ok_or("not a state")?;
        let rest = body.strip_prefix(self.id.as_bytes()).and_then(|r| r.strip_prefix(b":")).ok_or("another board")?;
        Ok(Checkpoint { data: rest.to_vec(), ..Checkpoint::default() })
    }
    fn report(&mut self, why: &str) -> Option<String> {
        Some(format!("reason: {why}\nfake registers\n"))
    }
}

fn dir(name: &str) -> PathBuf {
    let d =
        std::env::temp_dir().join(format!("window_test_{name}_{}", std::process::id())).join(".mstarfw").join("window");
    let _ = std::fs::remove_dir_all(&d);
    d
}

fn app(name: &str, halt_at: Option<u32>) -> (App<Board, Fills>, PathBuf) {
    let d = dir(name);
    let sim = Board { tick: 0, presses: 0, halt_at, id: "fake-board" };
    let mut a = App::new(sim, Fills(Canvas::new(64, 32)), view(), 100);
    a.set_window_dir(d.clone()).unwrap();
    a.set_auto_checkpoints(500);
    (a, d)
}

fn tap(a: &mut App<Board, Fills>, k: Key) {
    a.on_input(Input::KeyDown(k)).unwrap();
    a.on_input(Input::KeyUp(k)).unwrap();
    a.tick().unwrap();
    a.tick().unwrap();
}

fn read_report(a: &App<Board, Fills>) -> String {
    std::fs::read_to_string(a.report_file().expect("a report was written")).unwrap()
}

#[test]
fn a_halt_writes_a_report_and_the_strip_names_the_reason_and_the_file() {
    let (mut a, d) = app("halt", Some(2000));
    for _ in 0..10 {
        a.tick().unwrap();
    }
    tap(&mut a, Key::Enter);
    for _ in 0..20 {
        a.tick().unwrap();
    }
    let line = a.status_line();
    assert!(line.starts_with("HALTED UNKNOWN REGISTER 0XA02E6055 REPORT .mstarfw/window/report_1.txt"), "{line}");
    let text = read_report(&a);
    assert!(text.contains("reason: unknown register 0xA02E6055"), "{text}");
    assert!(text.contains("fake registers"));
    assert!(text.contains("input Key(\"ok\")"), "the key that came before the halt is in the log:\n{text}");
    assert!(text.contains("osd draw kind 6 rect [0, 0, 8, 4]"), "{text}");
    assert!(text.contains("HALT unknown register"));
    assert!(!text.contains("SECRETTEXT") && !text.contains("[1, 2, 3, 4]"), "no record bytes or strings in a report");
    let state = d.join("states").join("fake-board");
    assert!(std::fs::read_dir(&state).unwrap().any(|e| e.unwrap().file_name().to_string_lossy().starts_with("halt_")));
    assert!(text.contains("replay: emu restore"), "{text}");
    assert_eq!(std::fs::read_to_string(d.join(".gitignore")).unwrap().lines().last(), Some("*"));
}

#[test]
fn time_stops_at_a_halt_and_the_hotkey_writes_another_report() {
    let (mut a, _) = app("hotkey", None);
    a.tick().unwrap();
    assert!(a.report_file().is_none());
    tap(&mut a, Key::F(8));
    let first = a.report_file().unwrap().to_owned();
    assert!(std::fs::read_to_string(&first).unwrap().contains("requested with F8"));
    tap(&mut a, Key::F(8));
    assert_ne!(a.report_file().unwrap(), first, "each report is a new file");
}

#[test]
fn slots_save_and_load_the_whole_state() {
    let (mut a, _) = app("slots", None);
    for _ in 0..5 {
        a.tick().unwrap();
    }
    tap(&mut a, Key::F(5));
    assert!(
        a.status_line().contains("SAVED SLOT 1 .mstarfw/window/states/fake-board/slot1.emst"),
        "{}",
        a.status_line()
    );
    let saved = a.status().tick;
    for _ in 0..30 {
        a.tick().unwrap();
    }
    assert!(a.status().tick > saved + 1000);
    tap(&mut a, Key::F(9));
    assert!(a.status_line().contains("LOADED SLOT 1"), "{}", a.status_line());
    assert!(a.status().tick <= saved + 300, "time went back to the saved state: {} vs {saved}", a.status().tick);
    tap(&mut a, Key::F(7));
    assert_eq!(a.slot(), 2);
    tap(&mut a, Key::F(9));
    assert!(a.status_line().contains("NOTHING IN SLOT 2"), "{}", a.status_line());
    for _ in 0..12 {
        tap(&mut a, Key::F(7));
    }
    assert_eq!(a.slot(), 9, "slots stop at 9");
    for _ in 0..12 {
        tap(&mut a, Key::F(6));
    }
    assert_eq!(a.slot(), 1);
}

#[test]
fn a_state_of_another_board_is_refused_and_nothing_changes() {
    let (mut a, d) = app("refused", None);
    tap(&mut a, Key::F(5));
    let (mut b, _) = app("refused_b", None);
    b.set_window_dir(d.clone()).unwrap();
    // the same slot file under the other board's name: refused by the board check
    let from = d.join("states/fake-board/slot1.emst");
    let to = d.join("states/other/slot1.emst");
    std::fs::create_dir_all(to.parent().unwrap()).unwrap();
    std::fs::copy(from, to).unwrap();
    let sim = Board { tick: 0, presses: 0, halt_at: None, id: "other" };
    let mut c = App::new(sim, Fills(Canvas::new(64, 32)), view(), 100);
    c.set_window_dir(d).unwrap();
    tap(&mut c, Key::F(9));
    assert!(c.status_line().contains("LOAD REFUSED: another board"), "{}", c.status_line());
}

#[test]
fn rewind_steps_back_through_the_rolling_checkpoints_and_clears_a_halt() {
    let (mut a, _) = app("rewind", Some(6000));
    for _ in 0..80 {
        a.tick().unwrap();
    }
    assert!(a.status_line().starts_with("HALTED"), "{}", a.status_line());
    assert!(a.checkpoints() >= 3, "rolling checkpoints were taken: {}", a.checkpoints());
    let before = a.checkpoints();
    tap(&mut a, Key::Char('r'));
    assert!(!a.status_line().contains("HALTED"), "a rewind clears the halt: {}", a.status_line());
    assert!(a.status_line().contains("REWOUND TO TICK"), "{}", a.status_line());
    assert_eq!(a.checkpoints(), before - 1);
    let t1 = a.status().tick;
    tap(&mut a, Key::Char('r'));
    assert!(a.status().tick < t1, "the second R goes further back");
    for _ in 0..10 {
        a.on_input(Input::KeyDown(Key::Char('r'))).unwrap(); // no time passes, so no new checkpoint
    }
    assert!(a.status_line().contains("NOTHING TO REWIND"), "{}", a.status_line());
}

#[test]
fn an_input_takes_a_fresh_checkpoint_when_the_last_is_old() {
    let (mut a, _) = app("input", None);
    a.set_auto_checkpoints(100_000); // no periodic ones in this test
    a.tick().unwrap();
    let n = a.checkpoints();
    for _ in 0..30 {
        a.tick().unwrap();
    }
    tap(&mut a, Key::Enter);
    assert_eq!(a.checkpoints(), n + 1, "the key came with a checkpoint taken just before it");
}

#[test]
fn files_go_only_under_a_git_ignored_folder() {
    let (mut a, _) = app("ignored", None);
    let e = a.set_window_dir(PathBuf::from("/srv/repo/reports")).unwrap_err();
    assert!(e.contains(".mstarfw"), "{e}");
}

#[test]
fn a_side_that_cannot_checkpoint_still_halts_with_a_report() {
    struct Plain;
    impl Sim for Plain {
        fn events(&self) -> Vec<String> {
            DELL_EVENTS.iter().map(|s| (*s).to_owned()).collect()
        }
        fn press(&mut self, _: &str) -> Result<(), String> {
            Ok(())
        }
        fn release(&mut self) -> Result<(), String> {
            Ok(())
        }
        fn event(&mut self, _: &str) -> Result<(), String> {
            Ok(())
        }
        fn run(&mut self, _: u32) -> Result<Batch, String> {
            Err("stuck".into())
        }
    }
    let mut a = App::new(Plain, Fills(Canvas::new(64, 32)), view(), 100);
    a.set_window_dir(dir("plain")).unwrap();
    a.tick().unwrap();
    assert!(a.status_line().contains("REPORT"), "{}", a.status_line());
    let text = std::fs::read_to_string(a.report_file().unwrap()).unwrap();
    assert!(text.contains("no machine report") && text.contains("reason: stuck") || text.contains("stuck"), "{text}");
    a.on_input(Input::KeyDown(Key::F(5))).unwrap();
    assert!(a.status_line().contains("HALTED: REWIND OR LOAD FIRST"), "{}", a.status_line());
}

#[test]
fn the_help_lists_the_recorder_keys() {
    let all = LOOP_KEYS.join("\n");
    for k in ["F5", "F9", "F6 F7", "R:", "F8", ".MSTARFW/WINDOW", "EMU RESTORE"] {
        assert!(all.contains(k), "{k} missing from the key help");
    }
}
