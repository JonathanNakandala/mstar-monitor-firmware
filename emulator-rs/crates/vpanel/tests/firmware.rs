//! The panel's firmware path (`ld_tick`) against the `fald-core` port, on the real dump. Skips without it.
#![allow(clippy::unwrap_used)]

use std::path::PathBuf;

use fald_core::stages::led_byte;
use fald_core::{Curve, Dimmer, Firmware, Params, video};
use vpanel::firmware::{Mode, Panel};
use vpanel::patch;

fn dump() -> Option<Vec<u8>> {
    let given = std::env::var_os("VPANEL_DUMP").map(PathBuf::from);
    let path = given.unwrap_or_else(|| {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin")
    });
    emu_core::dump::read(path).ok()
}

/// Runs `scene` after a long black lead-in on both, and returns the number of updates whose LED bytes differ.
fn differences(panel: &mut Panel, params: Params, scene: &str) -> usize {
    let scene = video::scene(scene).unwrap();
    let black = fald_core::Frame::blank(0).block_stats();
    let mut port = Dimmer::new(Firmware::default(), params);
    for _ in 0..400 {
        panel.update(&black.0, &black.1).unwrap();
        port.frame(&black.0, &black.1);
    }
    (0..scene.len.min(90))
        .filter(|&i| {
            let (avg, peak) = scene.frame(i).block_stats();
            let real = panel.update(&avg, &peak).unwrap();
            led_byte(&real) != led_byte(&port.frame(&avg, &peak).0)
        })
        .count()
}

fn compare(image: &[u8], mode: Mode, edits: &[patch::Edit]) {
    let mut panel = Panel::boot(image, edits, mode).unwrap();
    let s = panel.settings;
    let (blend, curve) = if mode == Mode::Vivid { (8, 1) } else { (0, 2) };
    assert_eq!((s.strength, i64::from(s.blend), s.level), (255, blend, 0xFFFF));
    let params = Params {
        blend,
        output_curve: Curve::Table(panel.output_curve(curve).unwrap()),
        up: i64::from(s.rise),
        down: i64::from(s.fall),
        ..Params::default()
    };
    assert_eq!(differences(&mut panel, params, "highlight"), 0, "{mode:?}");
}

#[test]
fn ld_tick_equals_the_port_in_both_modes_and_patched() {
    let Some(image) = dump() else {
        eprintln!("skipped: no Dell dump");
        return;
    };
    compare(&image, Mode::Normal, &[]);
    compare(&image, Mode::Vivid, &[]);
    let fade = patch::parse(include_str!("../../../../mstarfw/patches/fald-fade-192-240.toml")).unwrap();
    assert_eq!(fade.len(), 2);
    compare(&image, Mode::Normal, &fade);
}

#[test]
fn patch_reader_refuses_what_it_cannot_apply() {
    assert!(patch::parse("name = \"x\"").is_err());
    assert!(patch::parse("[[edit]]\ntarget = \"flash\"\noffset = 1\nold = \"00\"\nnew = \"01\"").is_err());
    assert!(patch::parse("[[edit]]\ntarget = \"app\"\noffset = 1\nold = \"00\"\nnew = \"0102\"").is_err());
}
