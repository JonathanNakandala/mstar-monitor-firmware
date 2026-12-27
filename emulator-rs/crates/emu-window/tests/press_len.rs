//! How long a press is down in the firmware, at every redraw rate: between the firmware's debounce and its own repeat
//! (measured on the stock dump, `press.rs`: 50 to about 800 ticks is one step, 1000 ticks or more is two). A fake board
//! that logs the ticks of each run.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Calls, Fake, Fills, view};
use emu_osd::render::Canvas;
use emu_window::app::App;
use emu_window::command::Speed;
use emu_window::input::{Input, Key};
use emu_window::sim::{Batch, Sim};

struct Logging(Fake);

impl Sim for Logging {
    fn events(&self) -> Vec<String> {
        self.0.events()
    }
    fn press(&mut self, key: &str) -> Result<(), String> {
        self.0.press(key)
    }
    fn release(&mut self) -> Result<(), String> {
        self.0.release()
    }
    fn event(&mut self, name: &str) -> Result<(), String> {
        self.0.event(name)
    }
    fn run(&mut self, ticks: u32) -> Result<Batch, String> {
        self.0.calls.borrow_mut().push(format!("run {ticks}"));
        self.0.run(ticks)
    }
}

fn app(ticks: u32) -> (App<Logging, Fills>, Calls) {
    let calls = Calls::default();
    let fake = Fake { calls: calls.clone(), tick: 0, pressed: 0, pending: false };
    (App::new(Logging(fake), Fills(Canvas::new(64, 32)), view(), ticks), calls)
}

/// Ticks run between the `press` and the `release` of the first press.
fn down_ticks(calls: &Calls) -> u32 {
    let c = calls.borrow();
    let from = c.iter().position(|s| s.starts_with("press ")).unwrap();
    let to = c.iter().position(|s| s == "release").unwrap();
    c[from..to].iter().filter_map(|s| s.strip_prefix("run ")).map(|n| n.parse::<u32>().unwrap()).sum()
}

fn tap_down(a: &mut App<Logging, Fills>) {
    a.on_input(Input::KeyDown(Key::Down)).unwrap();
    a.on_input(Input::KeyUp(Key::Down)).unwrap();
    (0..4).for_each(|_| a.tick().unwrap());
}

#[test]
fn a_press_is_down_between_the_debounce_and_the_repeat_at_every_redraw_rate() {
    for ticks in [100, 300, 500, 800, 1000, 2000, 4000] {
        let (mut a, calls) = app(ticks);
        tap_down(&mut a);
        let d = down_ticks(&calls);
        assert!((100..=800).contains(&d), "ticks per redraw {ticks}: down for {d}: {:?}", calls.borrow());
    }
}

#[test]
fn the_speed_menu_does_not_lengthen_the_press() {
    for s in Speed::ALL {
        let (mut a, calls) = app(500);
        a.set_speed(s);
        tap_down(&mut a);
        let d = down_ticks(&calls);
        assert!((100..=800).contains(&d), "{s:?}: down for {d}: {:?}", calls.borrow());
    }
}

#[test]
fn a_press_at_the_idle_rate_is_still_a_full_press() {
    let (mut a, calls) = app(500);
    a.set_idle_ticks(10);
    (0..40).for_each(|_| a.tick().unwrap()); // quiet: the idle rate
    assert!(calls.borrow().iter().any(|s| s == "run 10"));
    tap_down(&mut a);
    let d = down_ticks(&calls);
    assert!((100..=800).contains(&d), "down for {d}: {:?}", calls.borrow());
}

#[test]
fn a_very_slow_redraw_still_keeps_the_key_down_long_enough() {
    let (mut a, calls) = app(10);
    tap_down(&mut a);
    (0..30).for_each(|_| a.tick().unwrap());
    let d = down_ticks(&calls);
    assert!((100..=800).contains(&d), "down for {d}");
}
