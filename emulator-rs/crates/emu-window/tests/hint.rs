//! The status line says "OK again for menu" while the Dell shortcut bar (ui 0x17, focus 3) is the foreground state, and not in
//! any other state or on a board whose states have no name. The default tier uses a fake board; the ignored tier boots the stock dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{Fills, view};
use emu_osd::render::Canvas;
use emu_window::app::App;
use emu_window::input::{Input, Key};
use emu_window::sim::{Batch, Sim, Status};
use emu_window::status::OK_HINT;

/// A board whose first press shows the shortcut bar and whose second shows the main menu (the Dell's states and focus values).
struct Steps {
    tick: u32,
    presses: u32,
    named: bool,
}

impl Sim for Steps {
    fn events(&self) -> Vec<String> {
        common::DELL_EVENTS.iter().map(|s| (*s).to_owned()).collect()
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
        let (ui, name, focus) = match self.presses {
            0 => (0x10, "picture", 0),
            1 => (0x17, "shortcut-bar", 3),
            _ => (0x18, "main-menu", 45),
        };
        let menu = self.named.then(|| name.to_owned());
        Ok(Batch { entries: Vec::new(), status: Status { tick: self.tick, ui: Some(ui), menu, focus: Some(focus) } })
    }
}

fn app(named: bool) -> App<Steps, Fills> {
    App::new(Steps { tick: 0, presses: 0, named }, Fills(Canvas::new(64, 32)), view(), 100)
}

fn tap(a: &mut App<Steps, Fills>) {
    a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    a.tick().unwrap();
    a.on_input(Input::KeyUp(Key::Enter)).unwrap();
    a.tick().unwrap();
}

fn has_hint(a: &App<Steps, Fills>) -> bool {
    a.status_line().to_uppercase().contains(&OK_HINT.to_uppercase())
}

#[test]
fn the_hint_shows_only_on_the_shortcut_bar_and_can_be_switched_off() {
    let mut a = app(true);
    a.tick().unwrap();
    assert!(!has_hint(&a), "picture: {}", a.status_line());
    tap(&mut a);
    assert!(has_hint(&a), "shortcut bar: {}", a.status_line());
    a.set_hint(false);
    assert!(!has_hint(&a));
    a.set_hint(true);
    tap(&mut a);
    assert!(!has_hint(&a), "main menu: {}", a.status_line());
}

#[test]
fn a_board_without_state_names_never_shows_it() {
    let mut a = app(false);
    tap(&mut a);
    assert_eq!(a.status().ui, Some(0x17));
    assert!(!has_hint(&a), "{}", a.status_line());
}

#[test]
#[ignore = "boots the Dell stock dump"]
fn the_stock_dump_shows_the_hint_after_the_first_ok_and_not_after_the_second() {
    use emu_window::session::{LoadOpts, load};
    let img = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    if !img.exists() {
        return;
    }
    let mut a = load(&img, &LoadOpts::default()).unwrap();
    (0..20).for_each(|_| a.tick().unwrap());
    let hint = |a: &emu_window::session::Live| a.status_line().to_uppercase().contains(&OK_HINT.to_uppercase());
    for expect in [true, false] {
        a.on_input(Input::KeyDown(Key::Enter)).unwrap();
        a.tick().unwrap();
        a.on_input(Input::KeyUp(Key::Enter)).unwrap();
        (0..40).for_each(|_| a.tick().unwrap());
        assert_eq!(hint(&a), expect, "{}", a.status_line());
    }
}
