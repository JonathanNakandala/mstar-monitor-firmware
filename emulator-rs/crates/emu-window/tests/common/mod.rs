//! A fake board for the loop tests.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used)]

use emu_osd::log::{Draw, Entry};
use emu_osd::render::Canvas;
use emu_window::app::App;
use emu_window::frame::View;
use emu_window::sim::{Batch, Painter, Sim, Status};
use std::cell::RefCell;
use std::rc::Rc;

pub const DELL_EVENTS: [&str; 10] = [
    "key_press_menu",
    "key_press_exit",
    "key_press_button1",
    "key_press_button2",
    "key_press_button3",
    "key_press_power",
    "key_release_all",
    "source_plug_dp1",
    "source_unplug_dp1",
    "tick",
];

/// What the fake saw, shared with the test.
pub type Calls = Rc<RefCell<Vec<String>>>;

/// A board that draws a bar whose width counts the presses; the UI state follows the last key.
pub struct Fake {
    pub calls: Calls,
    pub tick: u32,
    pub pressed: u32,
    pub pending: bool,
}

impl Sim for Fake {
    fn events(&self) -> Vec<String> {
        DELL_EVENTS.iter().map(|s| (*s).to_owned()).collect()
    }
    fn press(&mut self, key: &str) -> Result<(), String> {
        self.calls.borrow_mut().push(format!("press {key}"));
        self.pressed += 1;
        self.pending = true;
        Ok(())
    }
    fn release(&mut self) -> Result<(), String> {
        self.calls.borrow_mut().push("release".into());
        Ok(())
    }
    fn event(&mut self, name: &str) -> Result<(), String> {
        self.calls.borrow_mut().push(format!("event {name}"));
        Ok(())
    }
    fn run(&mut self, ticks: u32) -> Result<Batch, String> {
        self.tick += ticks;
        let mut entries = Vec::new();
        if std::mem::take(&mut self.pending) {
            let rec = 0xFF_FF_00_00u32.to_le_bytes().to_vec();
            let rect = [0, 0, 8 * self.pressed as i32, 4];
            entries.push(Entry::Draw(Draw { kind: 2, rect, rec, dc: 0, tick: self.tick, text: None }));
        }
        let ui = if self.pressed > 0 { 0x18 } else { 0x10 };
        Ok(Batch {
            entries,
            status: Status { tick: self.tick, ui: Some(ui), menu: Some("main-menu".into()), focus: None },
        })
    }
}

/// Fills the rectangle of each fill draw, nothing else.
pub struct Fills(pub Canvas);

impl Painter for Fills {
    fn paint(&mut self, entries: &[Entry]) -> bool {
        for e in entries {
            if let Entry::Draw(d) = e {
                let r = (d.rect[0], d.rect[1], d.rect[2], d.rect[3]);
                self.0.fill(r, [255, 0, 0], (0, 0, 64, 32));
            }
        }
        !entries.is_empty()
    }
    fn canvas(&self) -> &Canvas {
        &self.0
    }
}

pub fn view() -> View {
    View { crop: [0, 0, 64, 32], down: 1, background: 0x10_20_30, opacity: 63 }
}

pub fn app() -> (App<Fake, Fills>, Calls) {
    let calls = Calls::default();
    let sim = Fake { calls: calls.clone(), tick: 0, pressed: 0, pending: false };
    (App::new(sim, Fills(Canvas::new(64, 32)), view(), 100), calls)
}
