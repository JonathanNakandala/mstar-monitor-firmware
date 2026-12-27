//! A window that the firmware moves shows up at its new place in the live window's frame: fake board, the real
//! renderer on synthetic resources (no vendor bytes), headless presenter. Always runs.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_osd::log::{Draw, Entry};
use emu_osd::render::Renderer;
use emu_window::app::App;
use emu_window::frame::View;
use emu_window::present::Recorder;
use emu_window::sim::{Batch, Sim, Status};

#[path = "../../emu-osd/tests/common/mod.rs"]
mod synth;

/// Hands out one prepared batch of log entries per `run`.
struct Batches(Vec<Vec<Entry>>, u32);

impl Sim for Batches {
    fn events(&self) -> Vec<String> {
        Vec::new()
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
    fn run(&mut self, ticks: u32) -> Result<Batch, String> {
        self.1 += ticks;
        let entries = if self.0.is_empty() { Vec::new() } else { self.0.remove(0) };
        Ok(Batch { entries, status: Status { tick: self.1, ui: Some(0x18), menu: None, focus: None } })
    }
}

fn fill(rect: [i32; 4]) -> Entry {
    Entry::Draw(Draw { kind: 2, rect, rec: 0xffff_0000u32.to_le_bytes().to_vec(), dc: 0, tick: 0, text: None })
}

#[test]
fn the_frame_follows_a_window_the_firmware_moves() {
    let res = synth::resources();
    let moved = |x, y| Entry::Move { hwnd: 7, x, y, tick: 0 };
    let batches = vec![
        vec![Entry::Show { hwnd: 7, on: 1, tick: 0, last: None }, moved(4, 4), fill([4, 4, 6, 4])],
        vec![moved(40, 20)],
        vec![Entry::Show { hwnd: 7, on: 0, tick: 0, last: Some(7) }],
    ];
    let painter = emu_window::sim::RendererPainter(Renderer::new(&res, 64, 32, 0));
    let view = View { crop: [0, 0, 64, 32], down: 1, background: 0x10_20_30, opacity: 63 };
    let mut app = App::new(Batches(batches, 0), painter, view, 100);
    let mut rec = Recorder::default();
    let at = |rec: &Recorder, x: usize, y: usize| rec.last.as_ref().unwrap().px[y * 64 + x];
    app.tick().unwrap();
    app.render(&mut rec).unwrap();
    assert_eq!((at(&rec, 4, 4), at(&rec, 40, 20)), (0xFF_00_00, 0x10_20_30), "painted where the window sat");
    app.tick().unwrap();
    app.render(&mut rec).unwrap();
    assert_eq!((at(&rec, 4, 4), at(&rec, 40, 20), at(&rec, 45, 23)), (0x10_20_30, 0xFF_00_00, 0xFF_00_00), "moved");
    app.tick().unwrap();
    app.render(&mut rec).unwrap();
    assert_eq!(at(&rec, 40, 20), 0x10_20_30, "hidden: the picture shows the background again");
}
