//! A firmware switch on the real stock image (ignored tier: boots from the snapshot cache; skips without the dump).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::command::Command;
use emu_window::input::{Input, Key};
use emu_window::session::{LoadOpts, load};

#[test]
#[ignore = "boots the stock dump"]
fn loading_the_stock_image_twice_swaps_the_loop_and_reset_returns_to_the_start() {
    let img = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    if !img.exists() {
        eprintln!("skipped: no stock dump");
        return;
    }
    let o = LoadOpts::default();
    let mut a = load(&img, &o).unwrap();
    let at_start = (a.status().ui, a.status().menu.clone());
    for k in [Key::Enter, Key::Down] {
        a.on_input(Input::KeyDown(k)).unwrap();
        a.on_input(Input::KeyUp(k)).unwrap();
        (0..30).for_each(|_| a.tick().unwrap());
    }
    a.run(Command::Reset).unwrap();
    let now = (a.status().ui, a.status().menu.clone());
    assert_eq!(now, at_start, "reset is back at the menu state of the start");
    let b = load(&img, &o).unwrap();
    a.swap_in(b);
    assert_eq!((a.status().ui, a.status().menu.clone()), at_start, "a fresh load of the same image starts the same");
    assert!(a.menu_tree().find("save:1").is_some());
}
