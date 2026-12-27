//! The loop's live-use rules on a fake board: short taps, queued keys, idle rate, stopped machine, loop keys.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::*;
use emu_osd::render::Canvas;
use emu_window::app::App;
use emu_window::input::{Input, Key};
use emu_window::present::Recorder;
use emu_window::sim::{Batch, Sim};
use emu_window::source_attach::SourceAttach;
use std::cell::RefCell;
use std::rc::Rc;

#[test]
fn a_tap_shorter_than_a_redraw_still_reaches_the_firmware() {
    // Press and release in one redraw used to post both before any tick ran, so the key was lost.
    let (mut a, calls) = app();
    a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    a.on_input(Input::KeyUp(Key::Enter)).unwrap();
    assert_eq!(*calls.borrow(), ["press ok"], "the release waits for a tick");
    a.tick().unwrap();
    assert_eq!(*calls.borrow(), ["press ok"], "the tick ran with the key down");
    a.tick().unwrap();
    assert_eq!(*calls.borrow(), ["press ok", "release"]);
}

#[test]
fn keys_typed_fast_are_queued_not_dropped() {
    let (mut a, calls) = app();
    for k in [Key::Enter, Key::Down, Key::Up] {
        a.on_input(Input::KeyDown(k)).unwrap();
        a.on_input(Input::KeyUp(k)).unwrap();
    }
    for _ in 0..8 {
        a.tick().unwrap();
    }
    assert_eq!(*calls.borrow(), ["press ok", "release", "press down", "release", "press up", "release"]);
}

#[test]
fn idle_time_runs_slow_and_activity_runs_fast() {
    let (mut a, _) = app();
    a.set_idle_ticks(5);
    for _ in 0..40 {
        a.tick().unwrap();
    }
    let t0 = a.status().tick;
    a.tick().unwrap();
    assert_eq!(a.status().tick - t0, 5, "quiet: the idle rate");
    a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    a.on_input(Input::KeyUp(Key::Enter)).unwrap();
    let t1 = a.status().tick;
    a.tick().unwrap();
    assert_eq!(a.status().tick - t1, 100, "a key: the full rate again");
}

#[test]
fn a_stopped_machine_is_shown_and_time_stops() {
    struct Dead;
    impl Sim for Dead {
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
            Err("unknown register 0x1234".into())
        }
    }
    let mut a = App::new(Dead, Fills(Canvas::new(64, 32)), view(), 100);
    a.tick().unwrap();
    assert!(a.status_line().contains("HALTED UNKNOWN REGISTER 0X1234"), "{}", a.status_line());
    let mut rec = Recorder::default();
    a.render(&mut rec).unwrap();
    assert!(rec.titles[0].contains("HALTED"));
}

#[test]
fn hidden_pause_help_and_shot_keys() {
    let (mut a, calls) = app();
    a.tick().unwrap();
    assert!(a.status_line().contains("OSD HIDDEN"), "{}", a.status_line());
    let plain = a.window_frame().digest();
    a.on_input(Input::KeyDown(Key::Char('h'))).unwrap();
    assert_ne!(a.window_frame().digest(), plain, "the help box is drawn");
    a.on_input(Input::KeyUp(Key::Char('h'))).unwrap();
    a.on_input(Input::KeyDown(Key::Char('t'))).unwrap();
    let t = a.status().tick;
    a.tick().unwrap();
    assert_eq!(a.status().tick, t, "paused");
    assert!(a.status_line().contains("PAUSED"));
    a.on_input(Input::KeyDown(Key::F(12))).unwrap();
    assert!(a.take_shot() && !a.take_shot());
    assert!(calls.borrow().is_empty(), "loop keys never reach the machine");
}

#[test]
fn f1_attaches_computed_rows_where_the_source_map_says_direct_rows() {
    // the KTC and GP27U stock plug event's fixed rows read as 83 Hz on Display Info.
    struct Board(Rc<RefCell<Vec<String>>>);
    impl Sim for Board {
        fn events(&self) -> Vec<String> {
            DELL_EVENTS.iter().map(|s| (*s).to_owned()).collect()
        }
        fn press(&mut self, _: &str) -> Result<(), String> {
            Ok(())
        }
        fn release(&mut self) -> Result<(), String> {
            Ok(())
        }
        fn event(&mut self, name: &str) -> Result<(), String> {
            self.0.borrow_mut().push(format!("event {name}"));
            Ok(())
        }
        fn set_source(&mut self, s: SourceAttach) -> Result<(), String> {
            // 0x82c7: the capture h period of 4K60 (the fixed rows have 0x8200)
            let computed = s.schedule.map(|d| d.contains(&format!("[{},199]", 0xA026_0880_u32)));
            self.0.borrow_mut().push(format!("source {computed:?}"));
            Ok(())
        }
        fn run(&mut self, _: u32) -> Result<Batch, String> {
            Err("not run".into())
        }
    }
    for (board, want) in [
        ("ktc-m27p20p", vec!["source None", "source Some(true)"]),
        ("cooler-master-gp27u", vec!["source None", "source Some(true)"]),
        ("dell-up2718q", vec!["source None", "event source_plug_dp1"]),
    ] {
        let calls = Rc::new(RefCell::new(Vec::new()));
        let mut a = App::new(Board(calls.clone()), Fills(Canvas::new(64, 32)), view(), 100);
        a.set_source_board(board);
        a.post("source_plug_dp1").unwrap();
        assert_eq!(*calls.borrow(), want, "{board}: start-up");
        calls.borrow_mut().clear();
        a.on_input(Input::KeyDown(Key::F(1))).unwrap();
        a.on_input(Input::KeyUp(Key::F(1))).unwrap();
        assert_eq!(*calls.borrow(), want, "{board}: F1");
    }
}
