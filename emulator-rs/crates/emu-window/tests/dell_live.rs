//! The live loop on the real Dell boot, headless: taps shorter than a redraw, a slow human pace, the menu's own
//! inactivity timeout and a walk through every top-level menu. Ignored tier: boots the stock dump from the snapshot cache and
//! skips with a message when it is absent. Pictures are never stored, only the state line.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_osd::render::Renderer;
use emu_osd::res::Resources;
use emu_osd::{OsdMap, hook};
use emu_window::app::App;
use emu_window::frame::View;
use emu_window::input::{Input, Key};
use emu_window::present::Recorder;
use emu_window::sim::{EmuSim, RendererPainter};

fn names() -> Vec<(u32, String)> {
    [
        (0x10, "picture"),
        (0x17, "shortcut-bar"),
        (0x18, "main-menu"),
        (0x1c, "panel"),
        (0x20, "menu-panel"),
        (0x21, "personalize-panel"),
        (0x22, "others-panel"),
        (0x02, "no-signal"),
    ]
    .iter()
    .map(|(v, n)| (*v, (*n).to_owned()))
    .collect()
}

/// Runs `f` on a live app (settled, idle rate 10 as the window uses) over the stock image, or skips.
fn with_app(f: impl FnOnce(&mut App<EmuSim, RendererPainter<'_>>)) {
    let img = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    if !img.exists() {
        eprintln!("skipped: no stock dump");
        return;
    }
    let image = emu_core::dump::read(img).unwrap();
    let mut m = cache::booted(&image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let log = hook::install(&mut m, &map).unwrap();
    let res = Resources::from_flash(&image).unwrap();
    let mut renderer = Renderer::new(&res, map.canvas.0 as usize, map.canvas.1 as usize, 0);
    renderer.for_map(&map);
    let painter = RendererPainter(renderer);
    let probe =
        emu_keys::Probe { ui_state: map.ui_state, page_var: map.page_var, focus_word: map.focus_word, names: names() };
    let sim = EmuSim::new(m, log, probe).unwrap();
    let mut app = App::new(sim, painter, View::DELL_MENU, 500);
    app.set_idle_ticks(10);
    app.post("source_plug_dp1").and_then(|()| app.advance(10_000)).unwrap();
    f(&mut app);
}

fn tap(a: &mut App<EmuSim, RendererPainter<'_>>, k: Key, gap_frames: u32) {
    a.on_input(Input::KeyDown(k)).unwrap();
    a.on_input(Input::KeyUp(k)).unwrap(); // down and up inside one redraw: the old loop lost these
    for _ in 0..gap_frames {
        a.tick().unwrap();
    }
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 300,000 ticks"]
fn fast_taps_at_a_human_pace_keep_the_menu_up() {
    with_app(|a| {
        for k in [Key::Enter, Key::Enter, Key::Down, Key::Down, Key::Enter, Key::Escape, Key::Down, Key::Up] {
            tap(a, k, 150); // about 2.5 s between keys at 60 redraws a second
        }
        let line = a.status_line().to_uppercase();
        assert!(line.contains("MAIN-MENU") && !line.contains("HIDDEN"), "{line}");
        assert!(a.status().focus.is_some_and(|f| f != 45), "the focus moved: {line}");
    });
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 900,000 ticks"]
fn the_menu_hides_by_itself_when_left_alone_and_comes_back_with_a_key() {
    with_app(|a| {
        tap(a, Key::Enter, 60);
        tap(a, Key::Enter, 60);
        assert!(a.status_line().to_uppercase().contains("MAIN-MENU"));
        a.set_idle_ticks(0); // full rate: 500 ticks a redraw, the whole timeout in a few hundred redraws
        for _ in 0..200 {
            a.tick().unwrap();
        }
        let line = a.status_line().to_uppercase();
        assert!(line.contains("OSD HIDDEN"), "{line}");
        let mut rec = Recorder::default();
        a.render(&mut rec).unwrap();
        assert!(rec.titles.last().unwrap().contains("OSD HIDDEN"));
        tap(a, Key::Enter, 12);
        assert!(a.status_line().to_uppercase().contains("SHORTCUT-BAR"), "{}", a.status_line());
    });
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 600,000 ticks"]
fn every_top_level_menu_opens_and_nothing_is_left_unpainted() {
    with_app(|a| {
        tap(a, Key::Enter, 60);
        tap(a, Key::Enter, 60);
        for _ in 0..9 {
            tap(a, Key::Enter, 40);
            for _ in 0..4 {
                tap(a, Key::Down, 40);
            }
            tap(a, Key::Escape, 40);
            tap(a, Key::Down, 40);
        }
        let line = a.status_line().to_uppercase();
        assert!(line.contains("MAIN-MENU") && !line.contains("HALTED") && !line.contains("UNPAINTED"), "{line}");
    });
}
