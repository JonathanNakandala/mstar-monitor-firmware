//! The opt-in models in the window, headless. The first test needs no image; the others boot the stock Dell dump
//! (ignored tier) and skip when it is absent. No picture is stored.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_window::command::{Command, Outcome, keymap};
use emu_window::input::{Input, Key};
use emu_window::menu;
use emu_window::models::{self, Models};
use emu_window::session::{Live, LoadOpts, load};
use emu_window::status::{Extra, Status};
use std::path::{Path, PathBuf};

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
}

#[test]
fn keys_ids_and_the_shipped_profiles() {
    assert_eq!(keymap(Key::Char('e')), Some(Command::ToggleEngine));
    assert_eq!(keymap(Key::Char('i')), Some(Command::ToggleFindings));
    assert_eq!(menu::command("engine"), Some(Command::ToggleEngine));
    assert_eq!(menu::command("profile:"), Some(Command::SelectProfile(None)));
    assert_eq!(menu::command("profile:a.json"), Some(Command::SelectProfile(Some("a.json".into()))));
    assert_eq!(menu::command("event:ddc_capabilities_0"), Some(Command::PostEvent("ddc_capabilities_0".into())));
    assert_eq!(models::profiles_in(&root().join("data/settings")).len(), 5);
    assert_eq!(models::default_profiles(&root()).len(), 5);
    assert!(!Models::default().needs_power_on());
}

#[test]
fn the_status_line_calls_gradients_approximate() {
    let line = |gradients| Status::default().line_with(&Extra { gradients, ..Extra::default() });
    assert!(line(2).contains("GRADIENTS 2 (APPROXIMATE)"), "{}", line(2));
    assert!(!line(0).contains("GRADIENTS"));
}

fn dell(models: Models) -> Option<Live> {
    let img = root().join("../firmware-library/UP2718Q-full-1.bin");
    if !img.exists() {
        eprintln!("skipped: no stock dump");
        return None;
    }
    let mut app = load(&img, &LoadOpts { models, ..LoadOpts::default() }).unwrap();
    app.set_profiles(models::default_profiles(&root()));
    app.set_can_switch(true);
    Some(app)
}

fn press(app: &mut Live, k: Key) {
    app.on_input(Input::KeyDown(k)).unwrap();
    app.on_input(Input::KeyUp(k)).unwrap();
    for _ in 0..8 {
        app.tick().unwrap();
    }
}

#[test]
#[ignore = "boots the stock dump"]
fn without_models_nothing_is_added_to_the_strip() {
    let Some(mut app) = dell(Models::default()) else { return };
    assert!(!app.status_line().contains("WDOG") && !app.status_line().contains("DCACHE"), "{}", app.status_line());
    let tree = app.menu_tree();
    assert!(!tree.find("engine").unwrap().enabled);
    assert_eq!(tree.find("profile:").unwrap().checked, Some(true));
    assert!(app.run(Command::ToggleEngine).is_err());
    let out = app.run(Command::SelectProfile(None)).unwrap();
    assert_eq!(out, Outcome::Profile(None));
}

#[test]
#[ignore = "boots the stock dump"]
fn engine_picture_findings_and_a_profile() {
    let profile = root().join("data/settings/dell-hdr-normal.json");
    let models = Models {
        settings: Some(profile.clone()),
        gfx: true,
        watchdog: true,
        dcache: true,
        trust: vec!["0x262cb4:0x262d00".into()],
        ..Models::default()
    };
    let Some(mut app) = dell(models) else { return };
    assert_eq!(app.current_profile(), Some(profile.as_path()));
    assert!(app.status_line().contains("WDOG OFF") && app.status_line().contains("DCACHE"), "{}", app.status_line());
    press(&mut app, Key::Enter);
    press(&mut app, Key::Enter);
    let hooks = app.window_frame();
    press(&mut app, Key::Char('e'));
    assert!(app.engine_shown());
    let engine = app.window_frame();
    assert_eq!((engine.w, engine.h), (hooks.w, hooks.h));
    assert_ne!(engine, hooks, "the engine picture is another one");
    let background = engine.px.iter().filter(|p| **p == 0x20_20_28).count();
    assert!(background < engine.px.len() * 9 / 10, "the engine picture shows something: {background}");
    // a rewind puts the layer registers back and keeps the view
    app.run(Command::SaveSlot(Some(1))).ok();
    press(&mut app, Key::Escape);
    let after = app.window_frame();
    app.run(Command::Reset).unwrap();
    app.tick().unwrap();
    assert!(app.engine_shown() && app.window_frame().px != after.px);
    press(&mut app, Key::Char('i'));
    let lines = app.findings_lines().unwrap().join("\n");
    for want in ["WATCHDOG: NOT ARMED", "dcache:", "2D ENGINE LAYERS", "GOP", "TICK DELIVERY: NESTED"] {
        assert!(lines.contains(want), "{want} missing:\n{lines}");
    }
    assert!(!lines.contains("TRUST: NO REPORT"), "{lines}");
    eprintln!("{}\n{lines}", app.status_line());
    app.run(Command::PostEvent("ddc_capabilities_0".into())).unwrap();
    app.tick().unwrap();
}
