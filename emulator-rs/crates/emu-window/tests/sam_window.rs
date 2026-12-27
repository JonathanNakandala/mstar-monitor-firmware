//! The window path (`session::load`) on both Samsung G5 update images, keys pressed as a user
//! presses them. Skips (returns) when the images are not in the local library. Pictures hold vendor art: they are written
//! only if `SAM_DUMP` names a (git-ignored) folder.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::frame::Frame;
use emu_window::input::{Input, Key};
use emu_window::session::{Live, LoadOpts, load};
use std::path::PathBuf;

const DIR: &str = "firmware-library/mstar/mst9u4/samsung-odyssey-g5-lc34g55t";

fn find(file: &str) -> Option<PathBuf> {
    let p = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..").join(DIR).join(file);
    p.exists().then_some(p).or_else(|| {
        eprintln!("skipped: {file} is not in this checkout");
        None
    })
}

fn dump(f: &Frame, name: &str) {
    let Ok(dir) = std::env::var("SAM_DUMP") else { return };
    std::fs::create_dir_all(&dir).unwrap();
    let png = emu_osd::render::dump::png(&f.rgba(), f.w, f.h);
    std::fs::write(std::path::Path::new(&dir).join(format!("{name}.png")), png).unwrap();
}

/// Pixels of the OSD part (above the buttons and the status line) that are not the window background.
fn drawn(f: &Frame) -> usize {
    f.px[..f.w * (f.h - 64)].iter().filter(|p| **p != 0x20_20_28).count()
}

/// The OSD part of two frames is the same (the status line below carries the tick and a notice).
fn same_picture(a: &Frame, b: &Frame) -> bool {
    a.px[..a.w * (a.h - 64)] == b.px[..b.w * (b.h - 64)]
}

fn ran(a: &mut Live, ticks: u32, name: &str) -> (Frame, String) {
    a.advance(ticks).unwrap();
    let f = a.window_frame();
    let l = a.status_line().to_uppercase();
    println!("{name}: {} pixels, {l}", drawn(&f));
    assert!(!l.contains("HALTED"), "{l}");
    dump(&f, name);
    (f, l)
}

fn key(a: &mut Live, key: Key) {
    a.on_input(Input::KeyDown(key)).unwrap();
    a.on_input(Input::KeyUp(key)).unwrap();
}

fn tap(a: &mut Live, k: Key, name: &str) -> (Frame, String) {
    key(a, k);
    ran(a, 3000, name)
}

/// The menu walk as a user does it: the no-signal box, the joystick guide, its left item, the held key that
/// sets the menu flag, the source list; then a save slot and its load, which replays the log through the renderer.
fn walk(file: &str, build: &str, flag: Option<u32>) {
    let Some(p) = find(file) else { return };
    let mut a = load(&p, &LoadOpts::default()).unwrap();
    let (no_signal, l) = ran(&mut a, 1, &format!("{build}_0_no_signal"));
    assert!(l.contains("UI 0X04") && drawn(&no_signal) > 100_000, "{l}");

    let (guide, l) = tap(&mut a, Key::Enter, &format!("{build}_1_guide"));
    assert!(l.contains("UI 0X03 FOCUS 15") && drawn(&guide) > 40_000, "{l}");
    let (left, l) = tap(&mut a, Key::Left, &format!("{build}_2_guide_left"));
    assert!(l.contains("FOCUS 13") && !same_picture(&guide, &left), "{l}");

    a.on_input(Input::KeyDown(Key::Right)).unwrap();
    (0..16).for_each(|_| a.advance(500).unwrap());
    // the flag byte's address is known for 1005.3 only; on both builds the source list below needs it set
    if let Some(flag) = flag {
        assert_eq!(a.peek(flag, 1), Some(vec![1]), "a held 0F sets the menu flag");
    }
    a.on_input(Input::KeyUp(Key::Right)).unwrap();
    a.advance(3000).unwrap();
    let (list, l) = tap(&mut a, Key::Left, &format!("{build}_3_source_list"));
    assert!(l.contains("UI 0X1B") && drawn(&list) > 40_000, "{l}");

    key(&mut a, Key::F(5));
    let (moved, l) = tap(&mut a, Key::Down, &format!("{build}_4_source_down"));
    assert!(!same_picture(&list, &moved), "{l}");
    key(&mut a, Key::F(9));
    let (back, l) = ran(&mut a, 1, &format!("{build}_5_loaded"));
    assert!(same_picture(&list, &back), "{l}");
}

/// Frames of 500 ticks as the window runs them; no frame may stop the machine.
fn frames(a: &mut Live, n: u32, name: &str) -> String {
    (0..n).for_each(|_| a.advance(500).unwrap());
    let l = a.status_line().to_uppercase();
    println!("{name}: {l}");
    assert!(!l.contains("HALTED") && !l.contains("STUCK"), "{name}: {l}");
    dump(&a.window_frame(), name);
    l
}

fn tick_of(l: &str) -> u64 {
    let t = l.split("TICK ").nth(1).and_then(|t| t.split_whitespace().next());
    t.and_then(|t| t.parse().ok()).unwrap_or_else(|| panic!("no tick in {l}"))
}

/// Guide, its left item, the held key that sets the menu flag, the source list.
fn open_source_list(a: &mut Live, name: &str) -> Frame {
    for k in [Key::Enter, Key::Left] {
        key(a, k);
        frames(a, 6, &format!("{name}_guide"));
    }
    a.on_input(Input::KeyDown(Key::Right)).unwrap();
    frames(a, 16, &format!("{name}_hold"));
    a.on_input(Input::KeyUp(Key::Right)).unwrap();
    frames(a, 6, &format!("{name}_released"));
    key(a, Key::Left);
    let l = frames(a, 6, &format!("{name}_list"));
    assert!(l.contains("UI 0X1B"), "{l}");
    a.window_frame()
}

/// The user's sequence that chooses HDMI in the source list (flight recorder). The firmware waits inside the
/// handler of the last key until that key is let go: a tap, and a button held for a while, both have to come back.
fn choose_hdmi(file: &str, build: &str, held_frames: u32) {
    let Some(p) = find(file) else { return };
    let mut a = load(&p, &LoadOpts::default()).unwrap();
    frames(&mut a, 2, &format!("{build}_hdmi_0"));
    let on_dp = open_source_list(&mut a, &format!("{build}_hdmi"));
    key(&mut a, Key::Up);
    frames(&mut a, 6, &format!("{build}_hdmi_up"));
    a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    if held_frames > 0 {
        frames(&mut a, held_frames, &format!("{build}_hdmi_enter_down"));
    }
    a.on_input(Input::KeyUp(Key::Enter)).unwrap();
    let before = tick_of(&frames(&mut a, 60, &format!("{build}_hdmi_chosen")));
    // the main loop goes on afterwards, and a further key is taken
    let after = frames(&mut a, 20, &format!("{build}_hdmi_later"));
    assert!(tick_of(&after) >= before + 10_000, "{after}");
    // with no signal on the new input one key is taken without a menu and Left then opens the list, now marking HDMI
    key(&mut a, Key::Enter);
    frames(&mut a, 6, &format!("{build}_hdmi_next_key"));
    key(&mut a, Key::Left);
    let l = frames(&mut a, 6, &format!("{build}_hdmi_list_again"));
    assert!(l.contains("UI 0X1B"), "{l}");
    assert!(!same_picture(&on_dp, &a.window_frame()), "the selected input did not change");
}

/// The older reports (`report_2` to `report_4`): without a source the firmware powers down by itself, which was `STUCK` at
/// 0x2138d2 before `hooks.standby`.
#[test]
#[ignore = "boots the Samsung 1005.3 image and runs 200,000 ticks"]
fn samsung_1005_3_without_a_source_goes_on_in_the_window() {
    let Some(p) = find("samsung-odyssey-g5-lc34g55t_1005.3_update-image_2b4d48988693.bin") else { return };
    let mut a = load(&p, &LoadOpts::default()).unwrap();
    a.post("source_absent").unwrap();
    let l = frames(&mut a, 400, "1005_no_source");
    assert!(tick_of(&l) > 200_000, "{l}");
}

#[test]
#[ignore = "boots the Samsung 1005.3 image"]
fn samsung_1005_3_choosing_hdmi_returns() {
    choose_hdmi("samsung-odyssey-g5-lc34g55t_1005.3_update-image_2b4d48988693.bin", "1005", 0);
}

#[test]
#[ignore = "boots the Samsung 1005.3 image"]
fn samsung_1005_3_choosing_hdmi_with_enter_held_returns() {
    choose_hdmi("samsung-odyssey-g5-lc34g55t_1005.3_update-image_2b4d48988693.bin", "1005h", 40);
}

#[test]
#[ignore = "boots the Samsung 1012.1 image"]
fn samsung_1012_1_choosing_hdmi_returns() {
    choose_hdmi("samsung-odyssey-g5-lc34g55t_1012.1_update-image_08085c409172.bin", "1012", 0);
}

#[test]
#[ignore = "boots the Samsung 1005.3 image (about 121 M instructions)"]
fn samsung_1005_3_draws_its_menu_in_the_window() {
    walk("samsung-odyssey-g5-lc34g55t_1005.3_update-image_2b4d48988693.bin", "1005", Some(0x4c_ea6b));
}

#[test]
#[ignore = "boots the Samsung 1012.1 image (about 135 M instructions)"]
fn samsung_1012_1_draws_its_menu_in_the_window() {
    walk("samsung-odyssey-g5-lc34g55t_1012.1_update-image_08085c409172.bin", "1012", None);
}
