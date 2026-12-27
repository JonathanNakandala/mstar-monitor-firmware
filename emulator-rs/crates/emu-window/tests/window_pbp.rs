//! Ignored tier: the window path on the Dell stock dump. Pressing OK on the PBP option of the PIP/PBP mode list
//! once halted the window on `unknown register 0xa0205c08`; the same key sequence now keeps running, the PBP message shows
//! and the frame changes. Skips (returns) when the dump is not in the checkout.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::frame::Frame;
use emu_window::input::{Input, Key};
use emu_window::session::{Live, LoadOpts, load};

fn run(a: &mut Live, frames: u32) {
    (0..frames).for_each(|_| a.tick().unwrap());
}

/// Taps `key` and lets `after` virtual ticks pass (the walks of the keys tests use 300 held and 3000 to 20,000 after).
fn tap(a: &mut Live, key: Key, after: u32) {
    a.on_input(Input::KeyDown(key)).unwrap();
    a.advance(300).unwrap();
    a.on_input(Input::KeyUp(key)).unwrap();
    a.advance(after).unwrap();
    let l = a.status_line().to_uppercase();
    assert!(!l.contains("HALTED"), "{l}");
}

fn differing(a: &Frame, b: &Frame) -> usize {
    assert_eq!((a.w, a.h), (b.w, b.h));
    a.px.iter().zip(&b.px).filter(|(x, y)| x != y).count()
}

#[test]
#[ignore = "boots the Dell stock dump through the window path"]
fn pressing_ok_on_the_pbp_option_keeps_the_window_running_and_changes_the_frame() {
    let p = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    if !p.exists() {
        eprintln!("skipped: no stock dump");
        return;
    }
    let mut a = load(&p, &LoadOpts::default()).unwrap();
    run(&mut a, 30);
    let idle = a.window_frame();
    tap(&mut a, Key::Enter, 3000);
    tap(&mut a, Key::Enter, 3000);
    for _ in 0..4 {
        tap(&mut a, Key::Down, 3000);
    }
    tap(&mut a, Key::Enter, 8000);
    tap(&mut a, Key::Enter, 3000);
    let list = a.window_frame();
    for _ in 0..3 {
        tap(&mut a, Key::Down, 3000);
    }
    tap(&mut a, Key::Enter, 20000);
    let message = a.window_frame();
    a.advance(30000).unwrap();
    let after = a.window_frame();
    eprintln!("status after the key: {}", a.status_line());
    a.advance(20000).unwrap();
    let late = a.window_frame();
    let status = a.status_line();
    eprintln!("status later: {status}, pixels differing from the frame before: {}", differing(&after, &late));
    assert!(!status.to_uppercase().contains("HALTED"), "{status}");
    let (d_list, d_msg, d_after) = (differing(&idle, &list), differing(&list, &message), differing(&message, &after));
    eprintln!("pixels differing: idle->list {d_list}, list->message {d_msg}, message->later {d_after}");
    assert!(d_list > 1000 && d_msg > 1000, "the PBP option changed nothing visible");
}
