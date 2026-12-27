//! The whole Dell main-menu tree, strict. For each of the nine main menus: open it, press Down through the
//! first nine entries, OK into each, Back out; once with a single OK and once with a second OK plus an unplug and a plug
//! of the `DisplayPort` 1 source. One machine per menu keeps its state across entries (the HDMI input chosen in one entry
//! stays chosen, which is when the capture-bank and HDMI receiver reads of
//! `registers/dell-up2718q.menu_walk.registers.json` happen). No unknown register may halt the run. Ignored tier (skips
//! when the stock dump is absent), one test per menu.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::{Driver, Probe, parse};
use emu_machine::cache::{self, BootTarget};
use emu_testkit::repo_file;

fn script(menu: usize, entry: usize, variant: usize) -> String {
    let mut s = String::from("plug\nwait 10000\ntap ok 300 3000\ntap ok 300 3000\n");
    s.push_str(&"tap down 300 3000\n".repeat(menu));
    s.push_str("tap ok 300 8000\n");
    s.push_str(&"tap down 300 8000\n".repeat(entry));
    s.push_str("tap ok 300 20000\n");
    if variant == 1 {
        s.push_str("tap ok 300 20000\nunplug\nwait 20000\nplug\nwait 20000\n");
    }
    s.push_str(&"tap back 300 8000\n".repeat(4));
    s
}

/// Walks one menu on one strict machine; the first halt as a text.
fn walk_menu(image: &[u8], menu: usize) -> Option<String> {
    let mut m = cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let p = Probe { ui_state: Some(0x46_e088), page_var: Some(0x46_e134), focus_word: Some(0x3f_e22c), names: vec![] };
    let mut d = Driver::start(&mut m, p, 250).unwrap();
    for variant in 0..2 {
        for entry in 0..9 {
            for cmd in parse(&script(menu, entry, variant)).unwrap() {
                if let Err(e) = d.exec(&mut m, &cmd, &mut |_| {}) {
                    return Some(format!("menu {menu} entry {entry} variant {variant}: {e}, pc {:#x}", m.cpu.pc));
                }
            }
        }
    }
    None
}

fn check(menu: usize) {
    let Some(path) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let image = emu_core::dump::read(path).unwrap();
    let halt = walk_menu(&image, menu);
    assert!(halt.is_none(), "unknown registers halted the walk: {halt:?}");
}

macro_rules! menus {
    ($($name:ident = $menu:literal),+) => {$(
        #[test]
        #[ignore = "boots the Dell stock dump and walks about 160 key sequences"]
        fn $name() {
            check($menu);
        }
    )+};
}

// The nine main menus of the tree.
menus!(menu_0 = 0, menu_1 = 1, menu_2 = 2, menu_3 = 3, menu_4 = 4, menu_5 = 5, menu_6 = 6, menu_7 = 7, menu_8 = 8);
