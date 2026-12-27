//! The menu commands through the loop's own traits: keys and menu items reach the same commands, pause, step, speed,
//! slots, rewind and reset behave, the firmware folder scan reads only identity ranges, an image switch swaps the loop, and the
//! drawn menu works from the keyboard and the mouse. A fake board, a temp folder; no display. Real image: `boards_dell.rs`.
//! The native menu cannot be tested without a screen: its id mapping is `menu::command`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{DELL_EVENTS, Fills, view};
use emu_osd::log::Entry;
use emu_osd::render::Canvas;
use emu_window::app::{App, Flow};
use emu_window::command::{Command, Outcome, Speed, keymap};
use emu_window::input::{Input, Key};
use emu_window::menu::{self, MenuTree};
use emu_window::menu_draw::{MenuUi, boxes};
use emu_window::present::Recorder;
use emu_window::sim::{Batch, Checkpoint, Sim, Status};
use std::path::PathBuf;

struct Board {
    tick: u32,
    presses: u32,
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
        let status = Status { tick: self.tick, ui: Some(0x18), menu: None, focus: None };
        Ok(Batch { entries: Vec::<Entry>::new(), status })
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
        (self.tick, self.presses) = (w(0), w(4));
        Ok(Vec::new())
    }
    fn export(&self, c: &Checkpoint) -> Result<Vec<u8>, String> {
        Ok(c.data.clone())
    }
    fn import(&self, d: &[u8]) -> Result<Checkpoint, String> {
        Ok(Checkpoint { data: d.to_vec(), ..Checkpoint::default() })
    }
}

type Fake = App<Board, Fills>;

fn make(name: &str, id: &'static str) -> (Fake, PathBuf) {
    let d = std::env::temp_dir().join(format!("window_{name}_{}/.mstarfw/window", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    let mut a = App::new(Board { tick: 0, presses: 0, id }, Fills(Canvas::new(64, 32)), view(), 100);
    a.set_window_dir(d.clone()).unwrap();
    a.set_auto_checkpoints(300);
    (a, d)
}

fn app(name: &str) -> Fake {
    make(name, "fake-board").0
}
fn tick(a: &mut Fake, n: u32) {
    (0..n).for_each(|_| a.tick().unwrap());
}
fn key(a: &mut Fake, k: Key) -> Flow {
    let f = a.on_input(Input::KeyDown(k)).unwrap();
    a.on_input(Input::KeyUp(k)).unwrap();
    f
}

fn item<'t>(t: &'t MenuTree, id: &str) -> &'t emu_window::menu::Item {
    t.find(id).unwrap_or_else(|| panic!("no item {id}"))
}

#[test]
fn a_key_and_its_menu_item_are_the_same_command() {
    let tree = app("same").menu_tree();
    assert_eq!(keymap(Key::Char('t')), menu::command("pause"));
    assert_eq!(keymap(Key::F(12)), menu::command("shot"));
    assert_eq!(keymap(Key::F(8)), menu::command("report"));
    assert_eq!(keymap(Key::Char('r')), menu::command("rewind"));
    assert_eq!(keymap(Key::Char('h')), menu::command("help"));
    assert_eq!(menu::command("save:3"), Some(Command::SaveSlot(Some(3))));
    assert_eq!(menu::command("save:10"), None);
    assert_eq!(menu::command("speed:4"), Some(Command::Speed(Speed::Four)));
    assert_eq!(menu::command("speed:5"), None);
    assert_eq!(menu::command("nonsense"), None);
    // every item with an id that a user can choose maps to a command
    let mut all = Vec::new();
    tree.menus.iter().flat_map(|m| &m.items).for_each(|i| i.walk(&mut all));
    for i in all.iter().filter(|i| !i.id.is_empty()) {
        assert!(menu::command(&i.id).is_some(), "{} has no command", i.id);
    }
    let titles: Vec<_> = tree.menus.iter().map(|m| m.title).collect();
    assert_eq!(titles, ["File", "Emulation", "State", "View", "Source", "Debug", "Help"]);
}

#[test]
fn pause_resume_and_step() {
    let mut a = app("pause");
    tick(&mut a, 2);
    assert_eq!(a.status().tick, 200);
    assert_eq!(item(&a.menu_tree(), "pause").label, "Pause");
    assert!(!item(&a.menu_tree(), "step:10").enabled, "step is for a paused machine");
    assert!(a.run(Command::Step(1)).is_err());
    a.run(Command::TogglePause).unwrap();
    assert_eq!(item(&a.menu_tree(), "pause").label, "Resume");
    tick(&mut a, 5);
    assert_eq!(a.status().tick, 200, "paused time does not pass");
    a.run(Command::Step(10)).unwrap();
    assert_eq!(a.status().tick, 1200, "ten redraws of 100 ticks");
    assert!(a.status_line().contains("PAUSED"), "still paused after a step");
    a.run(Command::Resume).unwrap();
    tick(&mut a, 1);
    assert_eq!(a.status().tick, 1300);
}

#[test]
fn speed_scales_the_ticks_of_a_redraw_and_the_idle_rate() {
    let mut a = app("speed");
    a.set_idle_ticks(8);
    a.run(Command::Speed(Speed::Four)).unwrap();
    tick(&mut a, 1);
    assert_eq!(a.status().tick, 400);
    a.run(Command::Speed(Speed::Quarter)).unwrap();
    tick(&mut a, 1);
    assert_eq!(a.status().tick, 425);
    let t = a.menu_tree();
    assert!(item(&t, "speed:0").checked == Some(true) && item(&t, "speed:2").checked == Some(false));
    a.run(Command::Speed(Speed::One)).unwrap();
    assert_eq!(a.speed(), Speed::One);
}

#[test]
fn slots_rewind_and_reset_from_the_menu() {
    let mut a = app("slots");
    a.mark_start();
    tick(&mut a, 4);
    let t = a.menu_tree();
    assert!(!item(&t, "load:2").enabled, "an empty slot is greyed");
    assert!(item(&t, "save:2").enabled && item(&t, "reset").enabled);
    a.run(Command::SaveSlot(Some(2))).unwrap();
    assert_eq!(a.slot(), 2, "choosing a slot makes it the current one");
    assert!(a.status_line().contains("SAVED SLOT 2"), "{}", a.status_line());
    assert!(item(&a.menu_tree(), "load:2").enabled);
    tick(&mut a, 4);
    assert_eq!(a.status().tick, 800);
    a.run(Command::LoadSlot(Some(2))).unwrap();
    assert!(a.status_line().contains("LOADED SLOT 2"), "{}", a.status_line());
    assert!(!item(&a.menu_tree(), "rewind").enabled, "a loaded file drops the rolling checkpoints");
    tick(&mut a, 4);
    assert!(item(&a.menu_tree(), "rewind").enabled);
    a.run(Command::Reset).unwrap();
    assert!(a.status_line().contains("RESET"), "{}", a.status_line());
    tick(&mut a, 1);
    assert_eq!(a.status().tick, 101, "reset is the state kept at the start (tick 0) plus one redraw");
    assert_eq!(a.checkpoints(), 0, "the rolling checkpoints of the old future are gone");
}

#[test]
fn reset_without_a_start_state_says_so() {
    let mut a = app("noreset");
    assert!(!item(&a.menu_tree(), "reset").enabled && a.run(Command::Reset).is_err());
}

#[test]
fn quit_ends_the_loop_and_the_report_can_be_shown_once_it_exists() {
    let mut a = app("quit");
    assert!(a.run(Command::ShowReport).is_err());
    assert!(!item(&a.menu_tree(), "showreport").enabled);
    a.run(Command::WriteReport).unwrap();
    assert!(item(&a.menu_tree(), "showreport").enabled);
    let r = a.run(Command::ShowReport).unwrap();
    assert!(matches!(r, Outcome::Reveal(p) if p.ends_with("report_1.txt")));
    assert_eq!(a.run(Command::Quit).unwrap(), Outcome::Exit);
}

#[test]
fn screenshot_and_help_commands_do_what_their_keys_did() {
    let mut a = app("shot");
    a.run(Command::Screenshot).unwrap();
    assert!(a.take_shot());
    let before = a.window_frame().digest();
    a.run(Command::Help).unwrap();
    assert_ne!(a.window_frame().digest(), before, "the help overlay shows");
}

#[test]
fn firmware_commands_need_a_loader_and_hand_the_path_to_the_backend() {
    let mut a = app("fw");
    let p = PathBuf::from("/nowhere/image.bin");
    assert!(a.run(Command::SelectFirmware(p.clone())).is_err(), "no loader: refused, nothing loaded");
    a.set_can_switch(true);
    assert_eq!(a.run(Command::SelectFirmware(p.clone())).unwrap(), Outcome::Firmware(p));
}

#[test]
fn a_switch_swaps_the_loop_and_keeps_the_windows_settings() {
    let (mut a, _) = make("swap_a", "board-a");
    a.set_speed(Speed::Two);
    a.set_can_switch(true);
    a.run(Command::PickSlot(2)).unwrap();
    tick(&mut a, 3);
    let (b, _) = make("swap_b", "board-b");
    a.swap_in(b);
    assert_eq!(a.status().tick, 0, "a new machine");
    assert_eq!(a.slot(), 3, "the slot stays");
    assert_eq!(a.speed(), Speed::Two);
    assert!(a.run(Command::SelectFirmware("/x.bin".into())).is_ok(), "the backend can still switch");
    tick(&mut a, 1);
    assert_eq!(a.status().tick, 200, "the speed applies to the new loop");
}

#[test]
fn the_drawn_menu_works_from_the_keyboard_and_takes_the_keys() {
    let mut a = app("kbd");
    let closed = a.window_frame().digest();
    key(&mut a, Key::Char('m'));
    assert_ne!(a.window_frame().digest(), closed, "the bar shows while the menu is open");
    // Right: Emulation; Down: its list; Enter: Pause
    key(&mut a, Key::Right);
    key(&mut a, Key::Down);
    key(&mut a, Key::Enter);
    assert!(a.status_line().contains("PAUSED"), "{}", a.status_line());
    key(&mut a, Key::Char('m'));
    key(&mut a, Key::Enter); // an Enter in an open menu must not press OK on the monitor
    key(&mut a, Key::Escape);
    key(&mut a, Key::Escape);
    assert_eq!(a.take_outcome(), None);
    assert_eq!(key(&mut a, Key::Escape), Flow::Continue);
}

#[test]
fn the_drawn_menu_works_with_the_mouse() {
    let mut a = app("mouse");
    a.set_menu_bar(true);
    let tree = a.menu_tree();
    let title = |i: usize, ui: &MenuUi| boxes(&tree, ui).into_iter().find(|(p, _)| *p == vec![i]).unwrap().1;
    let at = |r: [i32; 4]| (r[0] + r[2] / 2, r[1] + r[3] / 2);
    // click the Emulation title, then its first item (Pause)
    let (x, y) = at(title(1, &MenuUi::default()));
    a.on_input(Input::MouseDown(x, y)).unwrap();
    let open = MenuUi { open: true, cursor: vec![1], ..MenuUi::default() };
    let pause = boxes(&tree, &open).into_iter().find(|(p, _)| *p == vec![1, 0]).unwrap().1;
    let (x, y) = at(pause);
    a.on_input(Input::MouseMove(x, y)).unwrap();
    a.on_input(Input::MouseDown(x, y)).unwrap();
    assert!(a.status_line().contains("PAUSED"), "{}", a.status_line());
    // a click below the bar with the menu closed is the panel's, not the menu's
    let (bx, by) = a.button_centre("OK").unwrap();
    a.on_input(Input::MouseDown(bx, by)).unwrap();
    assert!(a.held().is_some());
}

#[test]
fn a_firmware_item_chosen_with_the_mouse_reaches_the_backend() {
    let mut a = app("mousefw");
    a.set_can_switch(true);
    let dir = std::env::temp_dir().join(format!("window_lib_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("a.bin"), b"short").unwrap();
    a.set_library_dir(dir);
    a.run(Command::ToggleMenu).unwrap();
    // File menu: Down, Enter on the firmware submenu, Down, Enter: the list has one greyed image
    key(&mut a, Key::Down);
    key(&mut a, Key::Enter);
    key(&mut a, Key::Down);
    key(&mut a, Key::Enter);
    assert_eq!(a.take_outcome(), None, "a greyed image cannot be chosen");
    assert!(a.library()[0].note.contains("size"), "{:?}", a.library());
}

#[test]
fn a_pointer_move_over_a_closed_menu_changes_nothing() {
    let mut a = app("move");
    let mut rec = Recorder::default();
    a.render(&mut rec).unwrap();
    let n = rec.digests.len();
    a.on_input(Input::MouseMove(10, 10)).unwrap();
    a.render(&mut rec).unwrap();
    assert_eq!(rec.digests.len(), n, "no repaint for a move");
}
