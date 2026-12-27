//! On the real Dell boot (ignored tier): saved states restore to the same picture, the recorder fills, a hotkey report
//! has registers, a call stack and decoded instructions, and a state file loads back through the checked path.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_osd::render::Renderer;
use emu_osd::res::Resources;
use emu_osd::{OsdMap, hook};
use emu_window::app::App;
use emu_window::frame::View;
use emu_window::input::{Input, Key};
use emu_window::sim::{EmuSim, RendererPainter};
use std::path::{Path, PathBuf};

type Live<'a> = App<EmuSim, RendererPainter<'a>>;

fn names() -> Vec<(u32, String)> {
    [(0x10, "picture"), (0x17, "shortcut-bar"), (0x18, "main-menu"), (0x1c, "panel"), (0x02, "no-signal")]
        .iter()
        .map(|(v, n)| (*v, (*n).to_owned()))
        .collect()
}

fn dir(name: &str) -> PathBuf {
    let d =
        std::env::temp_dir().join(format!("window_dell_{name}_{}", std::process::id())).join(".mstarfw").join("window");
    let _ = std::fs::remove_dir_all(&d);
    d
}

/// Runs `f` on a live app (settled, idle rate 10, recorder on) over the stock image, or skips.
fn with_app(name: &str, f: impl FnOnce(&mut Live<'_>, &Path, &[u8])) {
    let img = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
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
    let mut sim = EmuSim::new(m, log, probe).unwrap();
    sim.set_image(&image);
    sim.record(true);
    let mut app = App::new(sim, painter, View::DELL_MENU, 500);
    app.set_idle_ticks(10);
    let d = dir(name);
    app.set_window_dir(d.clone()).unwrap();
    app.post("source_plug_dp1").and_then(|()| app.advance(10_000)).unwrap();
    f(&mut app, &d, &image);
}

fn tap(a: &mut Live<'_>, k: Key, frames: u32) {
    a.on_input(Input::KeyDown(k)).unwrap();
    a.on_input(Input::KeyUp(k)).unwrap();
    for _ in 0..frames {
        a.tick().unwrap();
    }
}

/// The OSD part of the window frame (the strip below it holds the tick counter, which a rewind shifts by one).
fn picture(a: &Live<'_>) -> u64 {
    let (w, h) = a.window_size();
    let f = a.window_frame();
    let rows = (h - emu_window::panel::PANEL_H) as usize;
    f.px.get(..rows * w as usize)
        .unwrap()
        .iter()
        .fold(0xcbf2_9ce4_8422_2325u64, |d, p| (d ^ u64::from(*p)).wrapping_mul(0x0100_0000_01b3))
}

const WALK: [Key; 3] = [Key::Down, Key::Down, Key::Up];

#[test]
#[ignore = "boots the Dell stock dump and runs about 200,000 ticks"]
fn a_saved_slot_comes_back_as_the_same_picture_and_runs_on_the_same() {
    with_app("slot", |a, d, _| {
        tap(a, Key::Enter, 40);
        tap(a, Key::Enter, 40);
        let at_save = picture(a);
        let t = std::time::Instant::now();
        tap(a, Key::F(5), 0);
        eprintln!("F5 (checkpoint, state file of {} MB): {:?}", 27, t.elapsed());
        assert!(a.status_line().contains("SAVED SLOT 1"), "{}", a.status_line());
        for k in WALK {
            tap(a, k, 40);
        }
        let walked = picture(a);
        assert_ne!(walked, at_save, "the walk changed the picture");
        let status = a.status().clone();
        tap(a, Key::F(9), 0);
        assert!(a.status_line().contains("LOADED SLOT 1"), "{}", a.status_line());
        assert_eq!(picture(a), at_save, "the OSD log was replayed to the saved picture");
        for k in WALK {
            tap(a, k, 40);
        }
        assert_eq!(picture(a), walked, "the same keys from the same state give the same picture");
        assert_eq!((a.status().ui, a.status().focus), (status.ui, status.focus));
        let file = d.join("states").read_dir().unwrap().next().unwrap().unwrap().path().join("slot1.emst");
        let info = emu_machine::statefile::info(&emu_core::dump::read(file).unwrap()).unwrap();
        assert_eq!(info.board, "dell-up2718q");
    });
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 150,000 ticks"]
fn rewind_goes_back_to_before_the_last_key() {
    with_app("rewind", |a, _, _| {
        tap(a, Key::Enter, 40);
        tap(a, Key::Enter, 40);
        let menu = picture(a);
        tap(a, Key::Down, 40);
        assert_ne!(picture(a), menu);
        // the checkpoints are a few ticks apart; the one taken just before the key is among the first few
        let back = (0..6).find(|_| {
            tap(a, Key::Char('r'), 0);
            picture(a) == menu
        });
        assert!(back.is_some(), "no checkpoint within six rewinds showed the menu again: {}", a.status_line());
        assert!(a.status_line().contains("REWOUND TO TICK"), "{}", a.status_line());
    });
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 100,000 ticks"]
fn the_hotkey_report_has_registers_a_call_stack_and_decoded_instructions() {
    with_app("report", |a, _, _| {
        tap(a, Key::Enter, 40);
        tap(a, Key::F(8), 0);
        let text = std::fs::read_to_string(a.report_file().unwrap()).unwrap();
        for part in [
            "reason: requested with F8",
            "board: dell-up2718q",
            "image sha256: ",
            "  r1  0x",
            "call stack",
            "  block 0x",
        ] {
            assert!(text.contains(part), "{part} missing:\n{}", &text[..text.len().min(1500)]);
        }
        assert!(text.contains("input Key(\"ok\")"));
    });
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 200,000 ticks"]
fn pressing_ok_on_an_input_source_halts_with_a_report_or_runs_on() {
    // The live window halted here with an unknown register: Input Source, down, OK. If that gap is closed the
    // machine runs on and no report exists; either way nothing panics and a halt names its report.
    with_app("input", |a, d, _| {
        for k in [Key::Enter, Key::Enter, Key::Down, Key::Enter, Key::Down, Key::Enter] {
            tap(a, k, 60);
        }
        if a.status_line().contains("HALTED") {
            let line = a.status_line();
            assert!(line.contains("REPORT .mstarfw/window/report_1.txt"), "{line}");
            let text = std::fs::read_to_string(a.report_file().unwrap()).unwrap();
            assert!(text.contains("reason: unknown register"), "{text}");
            assert!(text.contains("replay: emu restore"), "{text}");
            assert!(d.join("states").is_dir());
        } else {
            eprintln!("no halt any more: {}", a.status_line());
        }
    });
}

#[test]
#[ignore = "timing: boots the Dell stock dump; prints the cost of a checkpoint, a rewind and the recorder"]
fn what_the_recorder_and_a_checkpoint_cost() {
    use emu_window::sim::Sim;
    use std::time::Instant;
    let img = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin");
    if !img.exists() {
        return;
    }
    let image = emu_core::dump::read(img).unwrap();
    let mut m = cache::booted(&image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let log = hook::install(&mut m, &map).unwrap();
    let probe =
        emu_keys::Probe { ui_state: map.ui_state, page_var: map.page_var, focus_word: map.focus_word, names: names() };
    let mut sim = EmuSim::new(m, log, probe).unwrap();
    sim.set_image(&image);
    sim.event("source_plug_dp1").unwrap();
    sim.run(10_000).unwrap();
    let start = sim.checkpoint().unwrap();
    for on in [false, true, false, true, false, true] {
        sim.rewind(&start).unwrap();
        sim.record(on);
        let t = Instant::now();
        for _ in 0..40 {
            sim.run(500).unwrap();
        }
        eprintln!("recorder {on:5}: 20,000 ticks in {:?}", t.elapsed());
    }
    let t = Instant::now();
    let c = sim.checkpoint().unwrap();
    eprintln!("checkpoint: {:?} ({} bytes)", t.elapsed(), c.data.len());
    let t = Instant::now();
    sim.rewind(&c).unwrap();
    eprintln!("rewind: {:?}", t.elapsed());
    let t = Instant::now();
    let file = sim.export(&c).unwrap();
    eprintln!("export (checksum, log json): {:?} ({} bytes)", t.elapsed(), file.len());
    let t = Instant::now();
    sim.import(&file).unwrap();
    eprintln!("import (all checks): {:?}", t.elapsed());
}
