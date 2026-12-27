//! The closed loop on the real dump: the firmware enters HDR from a modelled source, dims from its vsync interrupt, and
//! its wire output equals the direct-call path. Skips without the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use std::path::PathBuf;

use fald_core::stages::led_byte;
use fald_core::{Curve, Dimmer, Firmware, Frame, Grid, Params};
use vpanel::closed::{Link, Signal};
use vpanel::firmware::{Mode, Panel};
use vpanel::patch::{self, Edit};
use vpanel::picture::{Picture, StatSource};

struct Shot {
    avg: Grid,
    peak: Grid,
    whole: emu_devices::picture_stats::Frame,
}

fn shot(x: i64) -> Shot {
    let mut f = Frame::blank(0);
    f.rect(x, 980, 200, 200, 255);
    let p = Picture::grey(f);
    let (avg, peak) = p.statistics(StatSource::Max);
    Shot { avg, peak, whole: p.frame_statistics() }
}

fn dump() -> Option<Vec<u8>> {
    let given = std::env::var_os("VPANEL_DUMP").map(PathBuf::from);
    let path = given.unwrap_or_else(|| {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/UP2718Q-full-1.bin")
    });
    let data = emu_core::dump::read(path).ok();
    if data.is_none() {
        eprintln!("skipped: no Dell dump");
    }
    data
}

fn boot(image: &[u8], edits: &[Edit], mode: Mode, link: Link, signal: Signal) -> Panel {
    let first = shot(400);
    Panel::boot_closed(image, edits, mode, link, signal, (&first.avg, &first.peak, first.whole)).unwrap()
}

fn step(panel: &mut Panel, s: &Shot) -> Grid {
    panel.publish(s.whole);
    panel.update(&s.avg, &s.peak).unwrap()
}

fn black() -> Shot {
    let p = Picture::grey(Frame::blank(0));
    let (avg, peak) = p.statistics(StatSource::Max);
    Shot { avg, peak, whole: p.frame_statistics() }
}

/// The video of the tests: a square that moves 16 pixels per picture.
fn video(i: i64) -> Shot {
    shot(400 + 16 * i.max(0))
}

#[test]
fn the_wire_output_equals_the_port_with_the_curve_the_firmware_loaded() {
    let Some(image) = dump() else { return };
    let fade = patch::parse(include_str!("../../../../mstarfw/patches/fald-fade-192-240.toml")).unwrap();
    for (edits, mode, link, curve, blend) in [
        (&[][..], Mode::Normal, Link::Hdmi, 2, 0),
        (&[][..], Mode::Vivid, Link::Dp, 1, 8),
        (&fade[..], Mode::Normal, Link::Hdmi, 2, 0),
    ] {
        let mut panel = boot(&image, edits, mode, link, Signal::Hdr10);
        panel.refresh_settings().unwrap();
        let s = panel.settings;
        assert_eq!((s.strength, s.level, i64::from(s.blend)), (255, 0xFFFF, blend), "{mode:?}");
        assert_eq!((s.rise, s.fall), if edits.is_empty() { (246, 246) } else { (192, 240) });
        // The firmware's own HDR entry loads Normal's output curve from the factory data in the EEPROM (none here, so
        // identity) and Vivid's from the image; the port gets whichever table is in the firmware's memory now.
        let table = panel.output_curve(curve).unwrap();
        let params = Params {
            blend,
            output_curve: Curve::Table(table.clone()),
            up: i64::from(s.rise),
            down: i64::from(s.fall),
            ..Params::default()
        };
        let mut port = Dimmer::new(Firmware::default(), params);
        // Black until the temporal filters of both have forgotten how they started, then the square.
        let (still, total) = (400, 520);
        let black = black();
        let (mut wire, mut ported) = (Vec::new(), Vec::new());
        for i in 0..total {
            let moving = video(i - still);
            let shot = if i < still { &black } else { &moving };
            wire.push(led_byte(&step(&mut panel, shot)));
            ported.push(led_byte(&port.frame(&shot.avg, &shot.peak).0));
        }
        let lag = |n: usize| (still as usize..wire.len()).filter(|&i| wire[i] != ported[i - n]).count();
        println!("{mode:?} {link:?}: pictures that differ from the port at lag 0/1: {}/{}", lag(0), lag(1));
        println!("{mode:?} curve {curve}: {:?}", table.iter().step_by(16).collect::<Vec<_>>());
        assert_eq!(lag(0), 0, "{mode:?} {link:?}");
        assert_ne!(lag(1), 0, "the video moves");
        let l = panel.closed().unwrap();
        println!("{mode:?} {link:?}: {} pictures, {} duty frames, {:?}", l.pictures, l.wire_frames, l.counts());
        assert_eq!(l.count("ld_tick"), l.pictures);
        assert_eq!(l.stats().borrow().acks, l.pictures);
        assert!(l.wire_frames >= 520, "one duty frame per picture once the drivers are started");
    }
}

#[test]
fn an_sdr_source_gets_no_duty_updates() {
    let Some(image) = dump() else { return };
    let mut panel = boot(&image, &[], Mode::Normal, Link::Hdmi, Signal::Sdr);
    for i in 0..200 {
        step(&mut panel, &video(i));
    }
    let l = panel.closed().unwrap();
    println!("SDR: {} pictures, {} duty frames, {:?}", l.pictures, l.wire_frames, l.counts());
    let before = l.wire_frames;
    for i in 200..300 {
        step(&mut panel, &video(i));
    }
    assert_eq!(panel.closed().unwrap().wire_frames, before);
}

#[test]
fn the_deblocking_step_and_the_dimming_manager_need_a_setting_the_firmware_never_makes() {
    let Some(image) = dump() else { return };
    let mut panel = boot(&image, &[], Mode::Normal, Link::Hdmi, Signal::Hdr10);
    let run = |panel: &mut Panel, n: i64| {
        for i in 0..n {
            step(panel, &video(i));
        }
        let l = panel.closed().unwrap();
        println!("{:?}", l.counts());
        ["statistics_peak_step_or_dbk_frame_step", "dynamic_dimming_manager", "dynamic_dimming_step"]
            .map(|name| l.count(name))
    };
    assert_eq!(run(&mut panel, 200), [0, 0, 0]);
    let written = panel.closed().unwrap().stats().borrow().enable_writes.clone();
    println!("enable byte written by the firmware: {written:x?}");
    assert!(written.iter().all(|v| v & 0xE0 == 0), "{written:x?}");

    // Named intervention 1: force the enable bits of the two adaptive steps.
    panel.closed().unwrap().stats().borrow_mut().forced_enable = 0xC0;
    let [dbk, manager, _] = run(&mut panel, 60);
    assert!(dbk > 0);
    assert_eq!(manager, 0);

    // Named intervention 2: settings byte 0xC55, the main loop's gate before the manager.
    panel.poke_setting(0xC55, 1).unwrap();
    let [_, manager, dimmer] = run(&mut panel, 120);
    assert!(manager > 0);
    assert_eq!(dimmer, 0, "the dimmer's run flag 0x4752db has no writer");
}
