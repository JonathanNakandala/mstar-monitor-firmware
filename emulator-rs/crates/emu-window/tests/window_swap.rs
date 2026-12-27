//! Ignored tier: the window path on the Dell stock dump. With PIP or PBP on, OK on the last panel entry (the video
//! swap [I]) no longer stops the frame loop in the poll of bit 7 of `0xa02057f9`. Prints a digest of the frame before and
//! after the key. Skips (returns) when the dump is not in the checkout.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::frame::Frame;
use emu_window::input::{Input, Key};
use emu_window::session::{Live, LoadOpts, load};

/// Taps `key` and lets `after` virtual ticks pass; the status line must not say halted or stuck.
fn tap(a: &mut Live, key: Key, after: u32) {
    a.on_input(Input::KeyDown(key)).unwrap();
    a.advance(300).unwrap();
    a.on_input(Input::KeyUp(key)).unwrap();
    a.advance(after).unwrap();
    let l = a.status_line().to_uppercase();
    assert!(!l.contains("HALTED") && !l.contains("STUCK"), "{l}");
}

/// FNV-1a over the pixels: enough to tell frames apart in a report.
fn digest(f: &Frame) -> u64 {
    f.px.iter().fold(0xcbf2_9ce4_8422_2325, |h, p| (h ^ u64::from(*p)).wrapping_mul(0x100_0000_01b3))
}

fn differing(a: &Frame, b: &Frame) -> usize {
    assert_eq!((a.w, a.h), (b.w, b.h));
    a.px.iter().zip(&b.px).filter(|(x, y)| x != y).count()
}

/// Opens PIP/PBP, picks mode `mode` (1 PIP small, 2 PIP large, 3 PBP), reopens the panel and presses OK on `entry`.
fn swap(mode: usize, entry: usize) {
    let p = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    if !p.exists() {
        eprintln!("skipped: no stock dump");
        return;
    }
    let mut a = load(&p, &LoadOpts::default()).unwrap();
    (0..30).for_each(|_| a.tick().unwrap());
    for _ in 0..2 {
        tap(&mut a, Key::Enter, 3000);
    }
    for _ in 0..4 {
        tap(&mut a, Key::Down, 3000);
    }
    tap(&mut a, Key::Enter, 8000);
    tap(&mut a, Key::Enter, 3000);
    for _ in 0..mode {
        tap(&mut a, Key::Down, 3000);
    }
    tap(&mut a, Key::Enter, 20000);
    a.advance(30000).unwrap();
    for _ in 0..2 {
        tap(&mut a, Key::Enter, 3000);
    }
    tap(&mut a, Key::Enter, 8000);
    for _ in 0..entry {
        tap(&mut a, Key::Down, 3000);
    }
    let before = a.window_frame();
    tap(&mut a, Key::Enter, 3000);
    a.advance(40000).unwrap();
    let after = a.window_frame();
    a.advance(40000).unwrap();
    let late = a.window_frame();
    eprintln!(
        "mode {mode} entry {entry}: digest before {:016x}, after {:016x}, late {:016x}; pixels differing before->after {}, after->late {}; status {}",
        digest(&before),
        digest(&after),
        digest(&late),
        differing(&before, &after),
        differing(&after, &late),
        a.status_line()
    );
    assert!(!a.status_line().to_uppercase().contains("HALTED"));
}

#[test]
#[ignore = "boots the Dell stock dump through the window path"]
fn ok_on_the_swap_entry_keeps_the_window_running_in_pbp() {
    swap(3, 3);
}

#[test]
#[ignore = "boots the Dell stock dump through the window path"]
fn ok_on_the_swap_entry_keeps_the_window_running_in_pip_small() {
    swap(1, 4);
}
