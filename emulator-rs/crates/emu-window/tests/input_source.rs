//! On a fake board a click on OK reaches the firmware exactly like Enter, whether the mouse-up comes in the same redraw
//! or several redraws later, at any delay after the start.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::app;
use emu_window::input::{Input, Key};

fn run(key: bool, delay: u32, gap: u32) -> Vec<String> {
    let (mut a, calls) = app();
    (0..delay).for_each(|_| a.tick().unwrap());
    let (x, y) = a.button_centre("OK").unwrap();
    a.on_input(if key { Input::KeyDown(Key::Enter) } else { Input::MouseDown(x, y) }).unwrap();
    (0..gap).for_each(|_| a.tick().unwrap());
    a.on_input(if key { Input::KeyUp(Key::Enter) } else { Input::MouseUp(x, y) }).unwrap();
    (0..6).for_each(|_| a.tick().unwrap());
    calls.borrow().clone()
}

#[test]
fn a_click_on_ok_makes_the_same_firmware_calls_as_enter() {
    for delay in [0, 50, 288, 800] {
        for gap in [0, 1, 5] {
            let (k, c) = (run(true, delay, gap), run(false, delay, gap));
            assert!(k.iter().any(|s| s == "press ok"), "{k:?}");
            assert_eq!(k, c, "delay {delay} gap {gap}");
        }
    }
}
