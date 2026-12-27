//! Ignored tier: the window path (`session::load`: snapshot cache, recorder, settle) on the real KTC, GP27U and both UP3218K
//! images. Each test loads the image, boots through the cache, presses one key and checks that a frame the firmware drew shows
//! up (more than a thousand pixels differ from the idle frame). Skips (returns) when the image is not in the local library.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::frame::Frame;
use emu_window::input::{Input, Key};
use emu_window::session::{Live, LoadOpts, load};
use std::path::PathBuf;

fn find(rel: &str) -> Option<PathBuf> {
    let p = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..").join(rel);
    p.exists().then_some(p).or_else(|| {
        eprintln!("skipped: {rel} is not in this checkout");
        None
    })
}

/// Pixels that differ in the OSD part of the window (the rows above the 64 rows of buttons and status line).
fn differing(a: &Frame, b: &Frame) -> usize {
    assert_eq!((a.w, a.h), (b.w, b.h));
    let n = a.w * (a.h - 64);
    a.px[..n].iter().zip(&b.px[..n]).filter(|(x, y)| x != y).count()
}

fn run(a: &mut Live, frames: u32) {
    (0..frames).for_each(|_| a.tick().unwrap());
}

fn ok(a: &Live) {
    let l = a.status_line().to_uppercase();
    assert!(!l.contains("HALTED"), "{l}");
}

/// Writes the frame as a PNG under the folder named by `WINDOW_DUMP` (a git-ignored one: the pictures hold vendor art), if it is set.
fn dump(f: &Frame, name: &str) {
    let Ok(dir) = std::env::var("WINDOW_DUMP") else { return };
    let mut c = emu_osd::render::Canvas::new(f.w, f.h);
    c.buf = f.rgba();
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(std::path::Path::new(&dir).join(format!("{name}.png")), emu_osd::render::dump::canvas_png(&c, None))
        .unwrap();
}

/// Taps `key` (down and up in one redraw, as a click does); the frame is taken `frames` redraws later, while the page is still up (the
/// KTC exit page closes by itself after about eight redraws). `None` when the image is not in the checkout.
fn tapped(img: &str, key: Key, frames: u32) -> Option<(Frame, Frame)> {
    let p = find(img)?;
    let mut a = load(&p, &LoadOpts::default()).unwrap();
    ok(&a);
    run(&mut a, 30); // the walks of let the board settle for 15,000 ticks before the first key
    let idle = a.window_frame();
    a.on_input(Input::KeyDown(key)).unwrap();
    a.on_input(Input::KeyUp(key)).unwrap();
    run(&mut a, frames);
    let shown = a.window_frame();
    run(&mut a, 40);
    ok(&a);
    Some((idle, shown))
}

fn check(idle: &Frame, shown: &Frame, what: &str) {
    let n = differing(idle, shown);
    assert!(n > 1000, "{what}: only {n} pixels differ from the idle frame");
    dump(shown, &what.replace(' ', "_"));
}

#[test]
#[ignore = "boots the KTC image from the snapshot cache (about 8 s the first time)"]
fn ktc_loads_boots_and_a_key_draws_the_exit_page() {
    if let Some((idle, shown)) = tapped("M27P20P_Ger 2.0.3A-6E82.bin", Key::Escape, 4) {
        check(&idle, &shown, "KTC exit page");
    }
}

#[test]
#[ignore = "boots the GP27U image from the snapshot cache (about 8 s the first time)"]
fn gp27u_loads_boots_and_a_key_draws_the_input_page() {
    if let Some((idle, shown)) = tapped("Coolermaster GP27U.bin", Key::Char('1'), 4) {
        check(&idle, &shown, "GP27U raw_02 page");
    }
}

/// the start-up plug and F1 (now attached schedules) lock dp1: state and refresh x 10 of port record 0 after the start-up plug, after F2, and after F1 again.
fn startup_and_f1_lock(img: &str, records: u32) {
    let Some(p) = find(img) else { return };
    let mut a = load(&p, &LoadOpts::default()).unwrap();
    // the record's refresh is 600 with fixed rows too: the served h period is checked by `tests/live_loop.rs`
    let record = |a: &Live| {
        let r = a.peek(records, 0x30).unwrap();
        (r[0x10], u16::from_le_bytes([r[0x2C], r[0x2D]]))
    };
    let tap = |a: &mut Live, k, slices: u32| {
        a.on_input(Input::KeyDown(k)).unwrap();
        a.on_input(Input::KeyUp(k)).unwrap();
        (0..slices).for_each(|_| a.advance(500).unwrap());
        ok(a);
    };
    (0..20).for_each(|_| a.advance(500).unwrap());
    assert_eq!(record(&a), (4, 600), "start-up plug");
    tap(&mut a, Key::F(2), 20);
    assert_ne!(record(&a).0, 4, "F2");
    // the firmware closes the port after the loss and looks again at its next scan, up to about 45,000 ticks later
    tap(&mut a, Key::F(1), 100);
    assert_eq!(record(&a), (4, 600), "F1");
}

#[test]
#[ignore = "boots the KTC image from the snapshot cache"]
fn ktc_startup_plug_and_f1_lock() {
    startup_and_f1_lock("M27P20P_Ger 2.0.3A-6E82.bin", 0x0039_5754);
}

#[test]
#[ignore = "boots the GP27U image from the snapshot cache"]
fn gp27u_startup_plug_and_f1_lock() {
    startup_and_f1_lock("Coolermaster GP27U.bin", 0x0039_F764);
}

fn up3218k(file: &str) {
    let Some(p) = find(&format!("firmware-library/extracted/up3218k/{file}")) else { return };
    let mut a = load(&p, &LoadOpts::default()).unwrap();
    ok(&a);
    let idle = a.window_frame();
    for _ in 0..2 {
        a.on_input(Input::KeyDown(Key::Enter)).unwrap();
        a.on_input(Input::KeyUp(Key::Enter)).unwrap();
        run(&mut a, 60);
    }
    ok(&a);
    let shown = a.window_frame();
    check(&idle, &shown, &format!("UP3218K {}", &file[12..17]));
    // The menu block is at the bottom right of the canvas (crop 2300, 1400): its black side panel starts at about
    // (88, 76) of the frame and the corner above it is the window background; at the top left of the canvas it was at (100, 0).
    let at = |x: usize, y: usize| shown.px[y * shown.w + x] & 0xff_ffff;
    assert_eq!(at(200, 400), 0, "the menu's side panel is black at (200, 400)");
    assert_eq!(at(10, 10), 0x20_20_28, "nothing is drawn at the top left of the crop");
}

#[test]
#[ignore = "boots the UP3218K M2T204 image from the snapshot cache (about 126 M instructions)"]
fn up3218k_m2t204_loads_boots_and_ok_twice_draws_the_menu() {
    up3218k("dell-up3218k_M2T204_update-image_dc25f35062a5.bin");
}

#[test]
#[ignore = "boots the UP3218K M2T102 image from the snapshot cache (about 126 M instructions)"]
fn up3218k_m2t102_loads_boots_and_ok_twice_draws_the_menu() {
    up3218k("dell-up3218k_M2T102_update-image_5b6a81d04eb8.bin");
}
