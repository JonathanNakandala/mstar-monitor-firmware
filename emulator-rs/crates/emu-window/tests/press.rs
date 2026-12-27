//! One Down tap moves the menu exactly one item at the default rate, the idle rate and every speed, on the stock dump
//! through the window's own loader. Ignored tier: boots the stock dump from the snapshot cache; skips without it.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::command::Speed;
use emu_window::input::{Input, Key};
use emu_window::session::{Live, LoadOpts, load};

fn stock() -> Option<std::path::PathBuf> {
    let img = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    img.exists().then_some(img)
}

fn tap(a: &mut Live, k: Key, frames: u32) {
    a.on_input(Input::KeyDown(k)).unwrap();
    a.on_input(Input::KeyUp(k)).unwrap();
    (0..frames).for_each(|_| a.tick().unwrap());
}

fn menu(img: &std::path::Path) -> Live {
    let mut a = load(img, &LoadOpts::default()).unwrap();
    tap(&mut a, Key::Enter, 60);
    tap(&mut a, Key::Enter, 60);
    a
}

/// Items moved by one Down tap at `speed`, after `quiet` redraws of rest before it (the idle rate), then 6 redraws (the menu closes itself after about 17,000 ticks).
fn steps(img: &std::path::Path, speed: Speed, quiet: u32) -> i64 {
    let mut a = menu(img);
    a.set_speed(speed);
    (0..quiet).for_each(|_| a.tick().unwrap());
    let before = i64::from(a.status().focus.unwrap());
    tap(&mut a, Key::Down, 6);
    (i64::from(a.status().focus.unwrap()) - before) / 9
}

/// Measured before the fix (this test printed it for presses of N ticks): 1 to 20 ticks, no step; 50 to 800, one; 1000 and
/// 1500, two; 2000, three; 4000, five. At 2x speed a redraw is 1000 ticks and a tap moved the menu two items.
#[test]
#[ignore = "boots the Dell stock dump several times"]
fn one_down_tap_moves_exactly_one_item_at_every_speed_and_at_the_idle_rate() {
    let Some(img) = stock() else { return };
    for (speed, quiet) in [(Speed::One, 0), (Speed::One, 40), (Speed::Quarter, 0), (Speed::Two, 0), (Speed::Four, 0)] {
        assert_eq!(steps(&img, speed, quiet), 1, "{speed:?} after {quiet} quiet redraws");
    }
}
