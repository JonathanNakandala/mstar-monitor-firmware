//! The window logic with a fake emulator and a recording presenter: no display, no firmware, always runs.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_osd::render::Canvas;
use emu_window::app::Flow;
use emu_window::frame::{Frame, View};
use emu_window::input::{Controls, Input, Key};
use emu_window::present::{Presenter, Recorder};
use emu_window::script;

mod common;
use common::*;

#[test]
fn the_dell_buttons_and_keys() {
    let ev: Vec<String> = DELL_EVENTS.iter().map(|s| (*s).to_owned()).collect();
    let c = Controls::for_events(&ev);
    let labels: Vec<_> = c.buttons.iter().map(|b| b.label.as_str()).collect();
    // `up` is button2 and `down` is button3, which this event list has: all eight are there, in panel order
    assert_eq!(labels, ["OK", "UP", "DOWN", "BACK", "POWER", "BUTTON1", "PLUG", "UNPLUG"]);
    assert_eq!(c.button_for(Key::Enter), Some(0));
    assert_eq!(c.button_for(Key::Char('s')), Some(2));
    assert_eq!(c.button_for(Key::Escape), Some(3));
    assert_eq!(c.button_for(Key::F(2)), Some(7));
    assert_eq!(c.button_for(Key::Char('z')), None);
    assert!(c.describe()[0].starts_with("OK: Enter, Space, Right"));
}

#[test]
fn a_board_without_the_dell_keys_gets_its_raw_keys() {
    let ev: Vec<String> = ["key_press_raw_10", "key_press_raw_11", "source_plug_dp1"].map(String::from).to_vec();
    let c = Controls::for_events(&ev);
    let labels: Vec<_> = c.buttons.iter().map(|b| b.label.as_str()).collect();
    assert_eq!(labels, ["RAW_10", "RAW_11", "PLUG"]);
    assert_eq!(c.button_for(Key::Char('2')), Some(1));
}

#[test]
fn a_held_key_presses_once_and_releases_on_key_up() {
    let (mut a, calls) = app();
    assert_eq!(a.on_input(Input::KeyDown(Key::Enter)).unwrap(), Flow::Continue);
    a.on_input(Input::KeyDown(Key::Enter)).unwrap(); // repeat
    assert_eq!(a.held(), Some(0));
    a.tick().unwrap();
    a.on_input(Input::KeyUp(Key::Down)).unwrap(); // not the holder
    a.tick().unwrap();
    // The firmware sees one short press (it would repeat a held key by itself, one menu step per redraw); the button
    // stays lit and later presses of it are repeats until the user lets go
    assert_eq!(*calls.borrow(), ["press ok", "release"]);
    assert_eq!(a.held(), Some(0), "the user did not let go");
    a.on_input(Input::KeyUp(Key::Enter)).unwrap();
    a.tick().unwrap();
    assert_eq!(*calls.borrow(), ["press ok", "release"]);
    assert_eq!(a.held(), None);
    assert_eq!(a.on_input(Input::Close).unwrap(), Flow::Exit);
}

#[test]
fn a_click_on_the_panel_presses_and_a_plug_is_one_shot() {
    let (mut a, calls) = app();
    let (x, y) = a.button_centre("down").unwrap();
    a.on_input(Input::MouseDown(x, y)).unwrap();
    assert_eq!(a.held(), Some(2));
    a.tick().unwrap();
    a.on_input(Input::MouseUp(0, 0)).unwrap();
    a.tick().unwrap();
    let (x, y) = a.button_centre("PLUG").unwrap();
    a.on_input(Input::MouseDown(x, y)).unwrap();
    a.on_input(Input::MouseUp(x, y)).unwrap();
    a.on_input(Input::MouseDown(-5, -5)).unwrap(); // nothing there
    assert_eq!(*calls.borrow(), ["press down", "release", "event source_plug_dp1"]);
}

#[test]
fn the_frame_changes_when_the_firmware_draws_and_not_when_nothing_changed() {
    let (mut a, _) = app();
    let mut rec = Recorder::default();
    a.render(&mut rec).unwrap();
    let first = rec.digests[0];
    a.tick().unwrap(); // idle: only the tick count moves, the status line state does not
    a.tick().unwrap();
    a.render(&mut rec).unwrap();
    assert_eq!(rec.digests.len(), 2, "one frame for the first ui state, none for ticks alone");
    a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    a.render(&mut rec).unwrap(); // the button is lit
    a.tick().unwrap(); // the fake draws a bar
    a.render(&mut rec).unwrap();
    assert_eq!(rec.digests.len(), 4);
    assert!(rec.digests.iter().skip(1).all(|d| *d != first));
    let last = rec.last.as_ref().unwrap();
    assert_eq!((last.w, last.h), (64, 32 + 64));
    assert_eq!(last.px[0], 0xFF_00_00, "the bar at the top left of the frame");
    assert_eq!(last.px[40], 0x10_20_30, "background where nothing was drawn");
    assert!(rec.titles.last().unwrap().contains("UI 0x18"), "{:?}", rec.titles);
}

#[test]
fn a_script_runs_headless_and_replays_to_the_same_frames() {
    let text = "frames 2\nkey enter 3\nshot after_ok\nclick up 2\nframes 1\nshot end\n";
    let run = || {
        let (mut a, calls) = app();
        let mut rec = Recorder::default();
        let mut shots: Vec<(String, u64)> = Vec::new();
        script::run(&mut a, &mut rec, &script::parse(text).unwrap(), &mut |n, f: &Frame| {
            shots.push((n.to_owned(), f.digest()));
        })
        .unwrap();
        let calls = calls.borrow().clone();
        (calls, shots, rec.digests)
    };
    let (calls, shots, digests) = run();
    assert_eq!(calls, ["press ok", "release", "press up", "release"]);
    assert_eq!(shots.iter().map(|s| s.0.as_str()).collect::<Vec<_>>(), ["after_ok", "end"]);
    assert_ne!(shots[0].1, shots[1].1);
    assert_eq!(run(), (calls, shots, digests));
}

#[test]
fn script_errors_name_the_line() {
    assert!(script::parse("frames 1\nfrobnicate\n").unwrap_err().starts_with("line 2: unknown step"));
    assert!(script::parse("down nokey\n").unwrap_err().contains("no key"));
    assert!(script::parse("frames\n").unwrap_err().contains("argument"));
    assert_eq!(script::parse("key f2 4\n").unwrap().len(), 3);
}

#[test]
fn compose_shows_the_background_shrinks_and_mixes_opacity() {
    let mut c = Canvas::new(8, 4);
    c.fill((0, 0, 4, 4), [200, 100, 0], (0, 0, 8, 4));
    let v = View { crop: [0, 0, 8, 4], down: 1, background: 0x00_00_00, opacity: 63 };
    let f = v.compose(&c);
    assert_eq!((f.px[0], f.px[7]), (0xC8_64_00, 0));
    let half = View { opacity: 0, background: 0xFF_FF_FF, ..v }.compose(&c);
    assert_eq!(half.px[0], 0xFF_FF_FF, "opacity 0 shows only the background");
    let small = View { down: 2, ..v }.compose(&c);
    assert_eq!((small.w, small.h, small.px[0], small.px[3]), (4, 2, 0xC8_64_00, 0));
    // a crop past the canvas edge stays background instead of reading out of range
    assert_eq!(View { crop: [6, 2, 8, 4], ..v }.compose(&c).px[0], 0);
}

#[test]
fn the_recorder_is_a_presenter() {
    let mut r = Recorder::default();
    r.present(&Frame::new(2, 2, 1)).unwrap();
    r.set_title("t");
    assert_eq!((r.digests.len(), r.titles.len()), (1, 1));
}
