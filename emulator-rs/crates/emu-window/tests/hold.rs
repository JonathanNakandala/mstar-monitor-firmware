//! One physical press is one press in the firmware however long it is held; a long hold repeats slowly like the
//! monitor's buttons; a click on every panel button reaches the firmware; focus loss lets go. A fake board, no display.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Calls, app};
use emu_window::input::{Input, Key};

fn presses(c: &Calls) -> usize {
    c.borrow().iter().filter(|s| s.starts_with("press ")).count()
}

#[test]
fn a_held_key_with_os_repeat_events_is_one_press() {
    let (mut a, calls) = app();
    a.on_input(Input::KeyDown(Key::Down)).unwrap();
    for _ in 0..10 {
        a.on_input(Input::KeyDown(Key::Down)).unwrap(); // a backend that does not drop the OS repeats
        a.tick().unwrap();
    }
    a.on_input(Input::KeyUp(Key::Down)).unwrap();
    (0..3).for_each(|_| a.tick().unwrap());
    assert_eq!(presses(&calls), 1, "{:?}", calls.borrow());
    assert_eq!(calls.borrow().iter().filter(|s| *s == "release").count(), 1);
}

#[test]
fn a_long_hold_repeats_slowly_after_half_a_second() {
    let (mut a, calls) = app();
    a.on_input(Input::KeyDown(Key::Down)).unwrap();
    (0..29).for_each(|_| a.tick().unwrap());
    assert_eq!(presses(&calls), 1, "no repeat before the delay");
    (0..40).for_each(|_| a.tick().unwrap());
    let n = presses(&calls);
    assert!((3..=6).contains(&n), "a slow repeat, not one per redraw: {n}");
    a.on_input(Input::KeyUp(Key::Down)).unwrap();
    (0..4).for_each(|_| a.tick().unwrap());
    assert_eq!(calls.borrow().last().map(String::as_str), Some("release"));
    assert!(a.held().is_none());
}

#[test]
fn a_click_held_for_a_while_is_one_press_too() {
    let (mut a, calls) = app();
    let (x, y) = a.button_centre("DOWN").unwrap();
    a.on_input(Input::MouseDown(x, y)).unwrap();
    (0..8).for_each(|_| a.tick().unwrap());
    a.on_input(Input::MouseUp(x, y)).unwrap();
    (0..3).for_each(|_| a.tick().unwrap());
    assert_eq!(presses(&calls), 1, "{:?}", calls.borrow());
}

#[test]
fn a_click_on_every_panel_button_reaches_the_firmware() {
    for (label, want) in [
        ("OK", "press ok"),
        ("UP", "press up"),
        ("DOWN", "press down"),
        ("BACK", "press back"),
        ("POWER", "press power"),
        ("BUTTON1", "press button1"),
        ("PLUG", "event source_plug_dp1"),
        ("UNPLUG", "event source_unplug_dp1"),
    ] {
        let (mut a, calls) = app();
        let (x, y) = a.button_centre(label).unwrap_or_else(|| panic!("no {label} button"));
        a.on_input(Input::MouseDown(x, y)).unwrap();
        a.tick().unwrap();
        a.on_input(Input::MouseUp(x, y)).unwrap();
        (0..3).for_each(|_| a.tick().unwrap());
        assert_eq!(calls.borrow().first().map(String::as_str), Some(want), "{label}: {:?}", calls.borrow());
        assert!(a.held().is_none(), "{label} is let go");
    }
}

#[test]
fn a_click_inside_one_redraw_still_reaches_the_firmware() {
    let (mut a, calls) = app();
    let (x, y) = a.button_centre("OK").unwrap();
    a.on_input(Input::MouseDown(x, y)).unwrap();
    a.on_input(Input::MouseUp(x, y)).unwrap();
    (0..3).for_each(|_| a.tick().unwrap());
    assert_eq!(*calls.borrow(), ["press ok", "release"]);
}

#[test]
fn losing_the_focus_lets_go_of_a_key_whose_release_never_comes() {
    let (mut a, calls) = app();
    a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    a.tick().unwrap();
    a.on_input(Input::FocusLost).unwrap();
    (0..3).for_each(|_| a.tick().unwrap());
    assert!(a.held().is_none());
    a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    a.tick().unwrap();
    assert_eq!(presses(&calls), 2, "{:?}", calls.borrow());
}
