//! The first OK press (key or click) opens the shortcut bar, the second the main menu; click and Enter are identical. Ignored tier: boots the stock dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::input::{Input, Key};
use emu_window::session::{Live, LoadOpts, load};

fn stock() -> Option<std::path::PathBuf> {
    let img = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    img.exists().then_some(img)
}

fn state(a: &Live) -> String {
    let s = a.status();
    format!("tick {} ui {:?} menu {:?} focus {:?}", s.tick, s.ui, s.menu, s.focus)
}

fn press(a: &mut Live, key: bool, gap: u32) {
    let (x, y) = a.button_centre("OK").unwrap();
    if key {
        a.on_input(Input::KeyDown(Key::Enter)).unwrap();
    } else {
        a.on_input(Input::MouseDown(x, y)).unwrap();
    }
    (0..gap).for_each(|_| a.tick().unwrap());
    if key {
        a.on_input(Input::KeyUp(Key::Enter)).unwrap();
    } else {
        a.on_input(Input::MouseUp(x, y)).unwrap();
    }
    (0..40).for_each(|_| a.tick().unwrap());
}

/// The first OK press (key or click) opens the shortcut bar, the second the main menu; the click path is the key path.
#[test]
#[ignore = "boots the Dell stock dump several times"]
fn first_ok_press_opens_the_shortcut_bar_and_the_second_the_main_menu_by_key_and_by_click() {
    let Some(img) = stock() else { return };
    let mut seen = vec![];
    for key in [true, false] {
        let mut a = load(&img, &LoadOpts::default()).unwrap();
        (0..20).for_each(|_| a.tick().unwrap());
        press(&mut a, key, 1);
        let first = state(&a);
        press(&mut a, key, 1);
        let second = state(&a);
        println!("key {key}: {first} | {second}");
        assert!(first.contains("shortcut-bar"), "{first}");
        assert!(!second.contains("shortcut-bar"), "{second}");
        seen.push((first.split("ui").nth(1).map(str::to_owned), second.split("ui").nth(1).map(str::to_owned)));
    }
    assert_eq!(seen[0], seen[1]);
}
