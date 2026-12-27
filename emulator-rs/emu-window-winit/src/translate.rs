//! Pure translation from winit values to `emu-window` inputs, and the integer scale. No window needed, so it is unit tested.

use emu_window::input::{Input, Key};
use emu_window::scale::Placement;
use winit::dpi::PhysicalPosition;
use winit::event::{ElementState, MouseButton};
use winit::keyboard::{Key as WKey, NamedKey};

/// The `emu-window` key for a winit logical key (`None`: the key means nothing to the monitor).
#[must_use]
pub fn map_key(k: &WKey) -> Option<Key> {
    Some(match k {
        WKey::Named(n) => match n {
            NamedKey::Enter => Key::Enter,
            NamedKey::Space => Key::Space,
            NamedKey::ArrowUp => Key::Up,
            NamedKey::ArrowDown => Key::Down,
            NamedKey::ArrowLeft => Key::Left,
            NamedKey::ArrowRight => Key::Right,
            NamedKey::Escape => Key::Escape,
            NamedKey::Backspace => Key::Backspace,
            NamedKey::F1 => Key::F(1),
            NamedKey::F2 => Key::F(2),
            NamedKey::F3 => Key::F(3),
            NamedKey::F4 => Key::F(4),
            NamedKey::F5 => Key::F(5),
            NamedKey::F6 => Key::F(6),
            NamedKey::F7 => Key::F(7),
            NamedKey::F8 => Key::F(8),
            NamedKey::F9 => Key::F(9),
            NamedKey::F12 => Key::F(12),
            _ => return None,
        },
        WKey::Character(c) => Key::Char(c.chars().next()?.to_ascii_lowercase()),
        _ => return None,
    })
}

/// A key event as an input. Repeats are dropped here (the app also ignores them, but a repeat must not become a release).
#[must_use]
pub fn key_input(k: &WKey, state: ElementState, repeat: bool) -> Option<Input> {
    if repeat {
        return None;
    }
    let key = map_key(k)?;
    Some(if state == ElementState::Pressed { Input::KeyDown(key) } else { Input::KeyUp(key) })
}

/// A left-button event at a position (physical pixels) as an input in frame pixels; other buttons mean nothing.
#[must_use]
pub fn mouse_input(
    state: ElementState,
    button: MouseButton,
    p: PhysicalPosition<f64>,
    place: &Placement,
) -> Option<Input> {
    if button != MouseButton::Left {
        return None;
    }
    let (x, y) = place.to_frame(p.x, p.y);
    Some(if state == ElementState::Pressed { Input::MouseDown(x, y) } else { Input::MouseUp(x, y) })
}

/// A pointer move to a position (physical pixels) as an input in frame pixels.
#[must_use]
pub fn move_input(p: PhysicalPosition<f64>, place: &Placement) -> Input {
    let (x, y) = place.to_frame(p.x, p.y);
    Input::MouseMove(x, y)
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_window::scale::{ScaleMode, ViewScale};

    fn ch(c: &str) -> WKey {
        WKey::Character(c.into())
    }

    #[test]
    fn named_and_character_keys_map() {
        assert_eq!(map_key(&WKey::Named(NamedKey::Enter)), Some(Key::Enter));
        assert_eq!(map_key(&WKey::Named(NamedKey::ArrowLeft)), Some(Key::Left));
        assert_eq!(map_key(&WKey::Named(NamedKey::F2)), Some(Key::F(2)));
        // Keys: F5 save, F6 and F7 slot, F8 report, F9 load, F12 screenshot (F5 to F9 were not mapped before)
        for (n, f) in [(NamedKey::F5, 5), (NamedKey::F6, 6), (NamedKey::F7, 7), (NamedKey::F8, 8), (NamedKey::F9, 9)] {
            assert_eq!(map_key(&WKey::Named(n)), Some(Key::F(f)));
        }
        assert_eq!(map_key(&WKey::Named(NamedKey::F12)), Some(Key::F(12)));
        assert_eq!(map_key(&WKey::Named(NamedKey::Shift)), None);
        assert_eq!(map_key(&ch("W")), Some(Key::Char('w')));
        assert_eq!(map_key(&ch("1")), Some(Key::Char('1')));
        assert_eq!(map_key(&WKey::Dead(None)), None);
    }

    #[test]
    fn every_dell_keyboard_key_reaches_a_button() {
        let events: Vec<String> =
            ["key_press_menu", "key_press_button2", "key_press_button3", "key_press_exit", "key_press_power"]
                .iter()
                .map(|s| (*s).to_owned())
                .collect();
        let c = emu_window::input::Controls::for_events(&events);
        for (k, label) in [
            (WKey::Named(NamedKey::Enter), "OK"),
            (WKey::Named(NamedKey::ArrowUp), "UP"),
            (ch("s"), "DOWN"),
            (WKey::Named(NamedKey::Escape), "BACK"),
            (ch("p"), "POWER"),
        ] {
            let Some(Input::KeyDown(key)) = key_input(&k, ElementState::Pressed, false) else { panic!("no input") };
            let b = c.button_for(key).map(|i| c.buttons[i].label.as_str());
            assert_eq!(b, Some(label), "{k:?}");
        }
    }

    #[test]
    fn press_release_and_repeat() {
        let k = WKey::Named(NamedKey::Space);
        assert_eq!(key_input(&k, ElementState::Pressed, false), Some(Input::KeyDown(Key::Space)));
        assert_eq!(key_input(&k, ElementState::Released, false), Some(Input::KeyUp(Key::Space)));
        assert_eq!(key_input(&k, ElementState::Pressed, true), None);
    }

    #[test]
    fn mouse_follows_the_placement_at_every_zoom() {
        let frame = (100, 50);
        let at = |v: ViewScale, win: (u32, u32), dpi: f64, x: f64, y: f64| {
            let p = Placement::new(v, win, frame, dpi);
            mouse_input(ElementState::Pressed, MouseButton::Left, PhysicalPosition::new(x, y), &p)
        };
        let z = |n| ViewScale { mode: ScaleMode::Zoom(n), smooth: false };
        assert_eq!(at(z(1), (100, 50), 1.0, 10.5, 20.0), Some(Input::MouseDown(10, 20)));
        // Retina, 1x: 200 by 100 physical pixels, each frame pixel two wide
        assert_eq!(at(z(1), (200, 100), 2.0, 401.0 / 2.0 + 0.5, 99.0), Some(Input::MouseDown(100, 49)));
        assert_eq!(at(z(3), (300, 150), 1.0, 299.0, 149.0), Some(Input::MouseDown(99, 49)));
        // fit in a window twice as wide: the frame is centred, 2x tall; the click on the picture's left edge is pixel 0
        let fit = ViewScale { mode: ScaleMode::Fit, smooth: false };
        assert_eq!(at(fit, (400, 100), 1.0, 100.0, 0.0), Some(Input::MouseDown(0, 0)));
        assert_eq!(at(fit, (400, 100), 1.0, 299.0, 99.0), Some(Input::MouseDown(99, 49)));
        let p = Placement::new(z(1), (100, 50), frame, 1.0);
        assert_eq!(mouse_input(ElementState::Pressed, MouseButton::Right, PhysicalPosition::new(5.0, 5.0), &p), None);
        assert_eq!(move_input(PhysicalPosition::new(7.0, 8.0), &p), Input::MouseMove(7, 8));
    }
}
