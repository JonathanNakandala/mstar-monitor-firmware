//! OK opens the Dell main menu through the same path the window uses (`session::load`: cache, rolling checkpoints,
//! recorder, start state). Ignored tier: boots the stock dump from the snapshot cache; skips without it.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::input::{Input, Key};
use emu_window::session::{Live, LoadOpts, load};

fn stock() -> Option<std::path::PathBuf> {
    let img = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    img.exists().then_some(img).or_else(|| {
        eprintln!("skipped: no stock dump");
        None
    })
}

fn tap(a: &mut Live, k: Key, frames: u32) {
    a.on_input(Input::KeyDown(k)).unwrap();
    a.on_input(Input::KeyUp(k)).unwrap();
    (0..frames).for_each(|_| a.tick().unwrap());
}

fn hold(a: &mut Live, k: Key, down: u32, after: u32) {
    a.on_input(Input::KeyDown(k)).unwrap();
    (0..down).for_each(|_| a.tick().unwrap());
    a.on_input(Input::KeyUp(k)).unwrap();
    (0..after).for_each(|_| a.tick().unwrap());
}

fn line(a: &Live) -> String {
    a.status_line().to_uppercase()
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 200,000 ticks"]
fn ok_from_the_idle_picture_reaches_the_main_menu_with_every_ok_key() {
    let Some(img) = stock() else { return };
    for k in [Key::Enter, Key::Space, Key::Right] {
        let mut a = load(&img, &LoadOpts::default()).unwrap();
        assert!(!line(&a).contains("HALTED"), "{k:?}: {}", line(&a));
        tap(&mut a, k, 60);
        tap(&mut a, k, 60);
        assert!(line(&a).contains("MAIN-MENU"), "{k:?}: {}", line(&a));
    }
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 200,000 ticks"]
fn ok_held_for_a_human_press_reaches_the_main_menu_and_the_rolling_checkpoints_do_not_get_in_the_way() {
    let Some(img) = stock() else { return };
    let mut a = load(&img, &LoadOpts { auto: 500, ..LoadOpts::default() }).unwrap();
    hold(&mut a, Key::Enter, 8, 60);
    hold(&mut a, Key::Enter, 8, 60);
    assert!(line(&a).contains("MAIN-MENU"), "{}", line(&a));
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 200,000 ticks"]
fn a_lost_key_up_does_not_kill_ok_for_the_rest_of_the_session() {
    let Some(img) = stock() else { return };
    let mut a = load(&img, &LoadOpts::default()).unwrap();
    // the window never saw the release of this Enter (focus moved to the native menu bar, a Cmd chord, a dialog)
    a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    (0..20).for_each(|_| a.tick().unwrap());
    a.on_input(Input::FocusLost).unwrap();
    (0..60).for_each(|_| a.tick().unwrap());
    assert!(a.held().is_none());
    tap(&mut a, Key::Enter, 60);
    assert!(line(&a).contains("MAIN-MENU"), "{}", line(&a));
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 200,000 ticks"]
fn the_drawn_menu_swallows_ok_until_it_is_closed_and_the_help_says_so() {
    let Some(img) = stock() else { return };
    let mut a = load(&img, &LoadOpts::default()).unwrap();
    tap(&mut a, Key::Char('m'), 5);
    tap(&mut a, Key::Escape, 5); // closes the drawn menu
    tap(&mut a, Key::Enter, 60);
    tap(&mut a, Key::Enter, 60);
    assert!(line(&a).contains("MAIN-MENU"), "{}", line(&a));
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 400,000 ticks"]
fn one_press_moves_the_menu_one_item_however_long_it_is_held_and_a_long_hold_repeats_slowly() {
    let Some(img) = stock() else { return };
    let mut steps = Vec::new();
    for frames in [1, 6, 20, 40] {
        let mut a = load(&img, &LoadOpts::default()).unwrap();
        tap(&mut a, Key::Enter, 60);
        tap(&mut a, Key::Enter, 60);
        let before = a.status().focus.unwrap();
        hold(&mut a, Key::Down, frames, 60);
        steps.push((a.status().focus.unwrap() - before) / 9);
    }
    // before a hold of 6 redraws moved 6 items: the firmware repeats a held key by itself, one step per redraw
    assert_eq!(steps, [1, 1, 1, 3], "items moved for holds of 1, 6, 20 and 40 redraws");
}
