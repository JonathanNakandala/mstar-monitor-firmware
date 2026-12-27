//! The DDC send box: keys go to the box while it is open and not to the monitor's buttons, and the history comes back.

#![allow(clippy::unwrap_used)]

mod common;

use common::{Fake, Fills, app};
use emu_window::app::App;
use emu_window::input::{Input, Key};

fn type_keys(a: &mut App<Fake, Fills>, keys: &[Key]) {
    for k in keys {
        a.on_input(Input::KeyDown(*k)).unwrap();
        a.on_input(Input::KeyUp(*k)).unwrap();
    }
}

#[test]
fn the_box_takes_the_keys_while_open() {
    let (mut a, _calls) = app();
    let plain = a.window_frame();
    type_keys(&mut a, &[Key::Char('x')]);
    assert_ne!(a.window_frame(), plain, "the box is drawn");
    // `1` is BUTTON1 on the monitor; in the box it is a digit, and nothing is held.
    a.on_input(Input::KeyDown(Key::Char('1'))).unwrap();
    assert_eq!(a.held(), None);
    type_keys(&mut a, &[Key::Char('0'), Key::Enter, Key::Up, Key::Escape]);
    assert_eq!(a.window_frame(), plain, "closed again");
}
