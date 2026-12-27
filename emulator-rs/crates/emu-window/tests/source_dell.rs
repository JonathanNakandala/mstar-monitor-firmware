//! The Source menu on the stock Dell dump (ignored tier, skips without the dump): what the firmware does
//! with each preset on dp1 and hdmi1 (UI state, HDR state byte, the Others > Display Info page), and that reset, rewind and
//! the save slots keep the sources. Pictures go under `.mstarfw/sourcemenu/shots/` (git-ignored: vendor art).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

use emu_window::command::Command;
use emu_window::input::{Input, Key};
use emu_window::session::{Live, LoadOpts, load};
use emu_window::source_panel::{PRESETS, Verb};
use std::path::PathBuf;

fn repo(relative: &str) -> PathBuf {
    std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..").join(relative)
}

/// The firmware's HDR state byte.
const HDR_STATE: u32 = 0x47_3650;

fn loaded() -> Option<Live> {
    let p = Some(repo("firmware-library/UP2718Q-full-1.bin")).filter(|p| p.is_file())?;
    let mut app = load(&p, &LoadOpts { auto: 0, ..LoadOpts::default() }).unwrap();
    app.set_idle_ticks(0);
    Some(app)
}

fn run(app: &mut Live, ticks: u32) {
    for _ in 0..ticks / 500 {
        app.advance(500).unwrap();
    }
    assert!(!app.status_line().starts_with("HALTED"), "{}", app.status_line());
}

fn verb(app: &mut Live, port: &str, v: &Verb) {
    app.source_verb(port, v).unwrap_or_else(|e| panic!("{port} {v:?}: {e}"));
}

fn tap(app: &mut Live, k: Key) {
    app.on_input(Input::KeyDown(k)).unwrap();
    app.advance(500).unwrap();
    app.on_input(Input::KeyUp(k)).unwrap();
    run(app, 4000);
}

fn shot(app: &Live, name: &str) -> String {
    let dir = repo(".mstarfw/sourcemenu/shots");
    std::fs::create_dir_all(&dir).unwrap();
    let f = app.window_frame();
    std::fs::write(dir.join(format!("{name}.png")), emu_osd::render::dump::png(&f.rgba(), f.w, f.h)).unwrap();
    format!("{:016x}", f.digest())
}

fn state(app: &Live) -> String {
    let s = app.status();
    let hdr = app.peek(HDR_STATE, 1).unwrap()[0];
    format!("ui {:#04x} focus {:?} hdr {hdr}", s.ui.unwrap_or(0), s.focus)
}

/// Main menu, then up once (the last entry, Others, however many entries HDR greys out), into it and into Display Info.
fn info_page(app: &mut Live, name: &str) {
    tap(app, Key::Enter);
    tap(app, Key::Enter);
    println!("{name}: menu {}", state(app));
    shot(app, &format!("{name}_menu"));
    tap(app, Key::Up);
    tap(app, Key::Enter);
    tap(app, Key::Enter);
    run(app, 4000);
    let digest = shot(app, &format!("{name}_info"));
    println!("{name}: info {} frame {digest} | {}", state(app), app.status_line());
}

#[test]
#[ignore = "boots the Dell stock dump and runs every preset on dp1 and hdmi1 (a minute or so)"]
fn each_preset_on_dp1_and_hdmi1_and_the_firmwares_reaction() {
    let Some(mut app) = loaded() else { return };
    for port in ["dp1", "hdmi1"] {
        for (id, _) in PRESETS {
            app.run(Command::Reset).unwrap();
            if port != "dp1" {
                verb(&mut app, "dp1", &Verb::Unplug);
                run(&mut app, 3000);
            }
            verb(&mut app, port, &Verb::Preset(id.to_owned()));
            run(&mut app, 20_000);
            println!("{port} {id}: settled {}", state(&app));
            shot(&app, &format!("{port}_{id}_settled"));
            info_page(&mut app, &format!("{port}_{id}"));
        }
    }
}

#[test]
#[ignore = "boots the Dell stock dump"]
fn the_verbs_reach_the_firmware_and_reset_rewind_and_slots_keep_the_sources() {
    let Some(mut app) = loaded() else { return };
    let dir = std::env::temp_dir().join(format!("emu_sourcemenu_{}", std::process::id()));
    app.set_window_dir(dir).unwrap();
    println!("start: {}", state(&app));
    for (name, v) in [("blank", Verb::Blank), ("regain", Verb::Plug), ("hotplug", Verb::Hotplug)] {
        verb(&mut app, "dp1", &v);
        let mut seen = String::new();
        for step in 1..=60_u32 {
            app.advance(500).unwrap();
            let now = state(&app);
            if now != seen {
                println!("dp1 {name} +{}: {now}", step * 500);
                shot(&app, &format!("verb_{name}_{step:02}"));
                seen = now;
            }
        }
    }
    // HDR on, saved in a slot; another source; load: the sources and the HDR state come back and stay
    verb(&mut app, "dp1", &Verb::Preset("4k60-hdr10".into()));
    run(&mut app, 10_000);
    assert_eq!(app.peek(HDR_STATE, 1).unwrap(), [1], "{}", state(&app));
    app.run(Command::SaveSlot(Some(1))).unwrap();
    let saved = app.source_panel().line(app.status().tick);
    verb(&mut app, "dp1", &Verb::Unplug);
    run(&mut app, 3000);
    verb(&mut app, "hdmi1", &Verb::Preset("1080p60".into()));
    run(&mut app, 10_000);
    app.run(Command::LoadSlot(Some(1))).unwrap();
    assert!(app.status_line().contains("LOADED SLOT 1"), "{}", app.status_line());
    assert_eq!(app.source_panel().line(app.status().tick), saved);
    run(&mut app, 10_000);
    assert_eq!(app.peek(HDR_STATE, 1).unwrap(), [1], "after load {}", state(&app));
    // reset: back to the start-up source, with no schedule left over
    app.run(Command::Reset).unwrap();
    run(&mut app, 10_000);
    assert_eq!(app.source_panel().line(0).unwrap(), "SRC DP1 4K60");
    assert_eq!(app.peek(HDR_STATE, 1).unwrap(), [0], "after reset {}", state(&app));
    // rewind: the checkpoint taken before the verb
    app.set_auto_checkpoints(100_000);
    run(&mut app, 2000);
    verb(&mut app, "dp1", &Verb::Blank);
    run(&mut app, 1000);
    app.run(Command::Rewind).unwrap();
    assert_eq!(app.source_panel().line(0).unwrap(), "SRC DP1 4K60", "{}", app.status_line());
    // F1 and F2 still post the stock events and take over from the menu
    verb(&mut app, "dp1", &Verb::Blank);
    run(&mut app, 1000);
    app.on_input(Input::KeyDown(Key::F(2))).unwrap();
    app.on_input(Input::KeyUp(Key::F(2))).unwrap();
    run(&mut app, 1000);
    assert_eq!(app.source_panel().line(0).unwrap(), "SRC NONE");
    app.on_input(Input::KeyDown(Key::F(1))).unwrap();
    app.on_input(Input::KeyUp(Key::F(1))).unwrap();
    run(&mut app, 10_000);
    assert_eq!(app.source_panel().line(0).unwrap(), "SRC DP1 4K60");
    println!("after F2, F1: {}", state(&app));
}

fn watch(app: &mut Live, name: &str) {
    let mut seen = String::new();
    for step in 1..=60_u32 {
        app.advance(500).unwrap();
        let now = state(app);
        if now != seen {
            println!("{name} +{}: {now}", step * 500);
            seen = now;
        }
    }
    shot(app, &format!("hdmi_{}", name.replace(' ', "_")));
    assert!(!app.status_line().starts_with("HALTED"), "{}", app.status_line());
}

#[test]
#[ignore = "boots the Dell stock dump"]
fn the_hdmi_ports_alone_and_beside_dp1() {
    let Some(mut app) = loaded() else { return };
    verb(&mut app, "hdmi1", &Verb::Preset("1080p60".into()));
    watch(&mut app, "hdmi1 beside dp1");
    info_page(&mut app, "hdmi_beside_dp1");
    for port in ["hdmi1", "hdmi2"] {
        app.run(Command::Reset).unwrap();
        verb(&mut app, "dp1", &Verb::Unplug);
        watch(&mut app, &format!("{port} dp1-unplugged"));
        verb(&mut app, port, &Verb::Preset("1080p60".into()));
        watch(&mut app, &format!("{port} plug"));
        verb(&mut app, port, &Verb::Hotplug);
        watch(&mut app, &format!("{port} hotplug"));
        verb(&mut app, port, &Verb::Preset("4k60-hdr10".into()));
        watch(&mut app, &format!("{port} to-hdr10"));
        verb(&mut app, port, &Verb::Unplug);
        watch(&mut app, &format!("{port} unplug"));
    }
}
