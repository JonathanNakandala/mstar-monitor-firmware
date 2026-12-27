//! The Custom menu's Signal screen against modeled sources: what each row says, that it follows the source while the
//! screen is up, and that looking changes nothing. Set `MENU_IMAGES` to the folder holding `fixes.bin`; `SIGNAL_OUT`
//! (optional) takes pictures, which contain vendor artwork. Emulator only: the values are the model's, not a monitor's.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_support::*;
use emu_machine::events::Schedule;
use emu_osd::render::{Renderer, dump};
use emu_osd::res::Resources;
use emu_osd::{OsdMap, hook};
use emu_source::{SourceFile, embedded_map, lower_events};
use emu_testkit::skip_unless;
use serde_json::{Value, json};

/// DP MSA MISC0 of receiver 1 (the Mini `DisplayPort`) and its adaptive sync bit (`MSA_TIMING_PAR_IGNORE`): the source
/// model lowers neither, so tests that need them add the rows.
const MISC0_8BIT: (u32, u8) = (0xA02C_3CB8, 0x20);
const ADAPTIVE_SYNC: (u32, u8) = (0xA000_52C0, 0x80);
const ROWS: u32 = 9;
const TEXT: usize = 28;

/// Attaches a plug of `signal` on `port` now, with `extra` register rows.
fn plug(k: &mut Keys, port: &str, signal: &str, extra: &[(u32, u8)]) {
    let link = if port.starts_with("dp") { "dp" } else { "hdmi" };
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"dell-up2718q","devices":{{"d":{{"kind":"pc","link":"{link}"}}}},"ports":{{"{port}":"d"}},
        "signals":{{"s":{signal}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"{port}","signal":"s"}}]}}"#
    );
    let file = SourceFile::parse(&text).unwrap();
    let map = embedded_map(&file.board).unwrap().unwrap();
    let mut events: Value = serde_json::from_str(&lower_events(&file, &map).unwrap().events_json(&map.board)).unwrap();
    if !extra.is_empty() {
        let entry = events["events"].as_array_mut().unwrap().iter_mut().find(|e| e["rows"].is_array()).unwrap();
        let rows = entry["rows"].as_array_mut().unwrap();
        for &(at, value) in extra {
            rows.retain(|r| r[0] != json!(at));
            rows.push(json!([at, value]));
        }
    }
    let schedule = Schedule::parse(&events.to_string(), &k.run.m.board().id, &k.run.m.board().events).unwrap();
    k.run.m.attach_events(&schedule).unwrap();
}

/// A power-on with the source plugged, up to the main menu.
fn boot(monitor: &Monitor, port: &str, signal: &str, extra: &[(u32, u8)]) -> Keys {
    let mut k = Keys::power_on(monitor);
    plug(&mut k, port, signal, extra);
    k.go("wait 95000");
    k.tap("ok", 2);
    k
}

/// The rows the screen holds, and that exactly those row windows are shown.
fn rows(k: &Keys) -> Vec<String> {
    let at = symbol("shown");
    let count = k.word_at(at);
    assert!(count <= ROWS);
    for i in 0..ROWS {
        assert_eq!(k.shown(row(i)), i < count, "row window {i}");
    }
    (0..count)
        .map(|i| {
            let bytes = k.run.m.read_memory(at + 4 + i * TEXT as u32, TEXT).unwrap();
            let end = bytes.iter().position(|&b| b == 0).unwrap();
            String::from_utf8(bytes[..end].to_vec()).unwrap()
        })
        .collect()
}

fn open(k: &mut Keys) {
    enter(k);
    open_signal(k);
    assert_eq!(k.focus(), row(0), "Signal screen");
}

fn screen_of(monitor: &Monitor, port: &str, signal: &str, extra: &[(u32, u8)]) -> Vec<String> {
    let mut k = boot(monitor, port, signal, extra);
    open(&mut k);
    let out = rows(&k);
    eprintln!("{port} {signal}: {out:?}");
    out
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn displayport_sources() {
    let monitor = skip_unless!(good("fixes"));
    let uhd = screen_of(&monitor, "dp1", r#"{"timing":"cta:97"}"#, &[MISC0_8BIT]);
    assert_eq!(
        uhd,
        [
            "Input: mDP",
            "Size: 3840 x 2160",
            "Refresh: 60 Hz",
            "Colour: RGB",
            "Range: Full",
            "Depth: 8 bit",
            "Monitor HDR: Off",
            "Link: 4 x 5.4 Gbit/s",
            "FreeSync: Off",
        ]
    );
    let fhd = screen_of(&monitor, "dp0", r#"{"timing":"cta:16"}"#, &[]);
    assert_eq!(fhd[..3], ["Input: DP", "Size: 1920 x 1080", "Refresh: 60 Hz"]);
    let yuv = screen_of(&monitor, "dp1", r#"{"timing":"cta:97","format":"ycbcr420"}"#, &[]);
    assert_eq!(yuv[3..6], ["Colour: YCbCr 4:2:0", "Range: Limited", "Depth: 8 bit"]);
    let hdr = screen_of(&monitor, "dp1", r#"{"timing":"cta:95","hdr":"hdr10","colorimetry":"bt2020"}"#, &[]);
    assert_eq!(hdr[2], "Refresh: 30 Hz");
    assert!(hdr.contains(&"Monitor HDR: PQ".to_owned()), "{hdr:?}");
    let sync = screen_of(&monitor, "dp1", r#"{"timing":"cta:97"}"#, &[ADAPTIVE_SYNC]);
    assert_eq!(sync.last().unwrap(), "FreeSync: On");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn hdmi_sources() {
    let monitor = skip_unless!(good("fixes"));
    // 8 bit sends no colour depth code and there is no DisplayPort link: neither row is there.
    let fhd = screen_of(&monitor, "hdmi1", r#"{"timing":"cta:16"}"#, &[]);
    assert_eq!(
        fhd,
        [
            "Input: HDMI 1",
            "Size: 1920 x 1080",
            "Refresh: 60 Hz",
            "Colour: RGB",
            "Range: Full",
            "Monitor HDR: Off",
            "FreeSync: Off",
        ]
    );
    let limited = screen_of(&monitor, "hdmi1", r#"{"timing":"cta:16","range":"limited","depth":10}"#, &[]);
    assert_eq!(limited[4..6], ["Range: Limited", "Depth: 10 bit"]);
    let y444 = screen_of(&monitor, "hdmi1", r#"{"timing":"cta:16","format":"ycbcr444","depth":12}"#, &[]);
    assert_eq!((y444[3].as_str(), y444[5].as_str()), ("Colour: YCbCr 4:4:4", "Depth: 12 bit"));
    // 4:2:2 is carried in a 12 bit container whatever the source renders: no depth row.
    let y422 = screen_of(&monitor, "hdmi1", r#"{"timing":"cta:16","format":"ycbcr422","depth":12}"#, &[]);
    assert_eq!(y422[3], "Colour: YCbCr 4:2:2");
    assert!(!y422.iter().any(|r| r.starts_with("Depth")), "{y422:?}");
    let y420 = screen_of(&monitor, "hdmi1", r#"{"timing":"cta:97","format":"ycbcr420","depth":10}"#, &[]);
    assert_eq!(y420[1..4], ["Size: 3840 x 2160", "Refresh: 60 Hz", "Colour: YCbCr 4:2:0"]);
    assert!(y420.contains(&"Depth: 10 bit".to_owned()), "{y420:?}");
    let hdr =
        screen_of(&monitor, "hdmi2", r#"{"timing":"cta:95","hdr":"hdr10","colorimetry":"bt2020","depth":10}"#, &[]);
    assert_eq!(hdr[..3], ["Input: HDMI 2", "Size: 3840 x 2160", "Refresh: 30 Hz"]);
    assert!(hdr.contains(&"Monitor HDR: PQ".to_owned()), "{hdr:?}");
    let hlg = screen_of(&monitor, "hdmi1", r#"{"timing":"cta:95","hdr":"hlg","colorimetry":"bt2020","depth":10}"#, &[]);
    assert!(hlg.contains(&"Monitor HDR: HLG".to_owned()), "{hlg:?}");
    let sync =
        screen_of(&monitor, "hdmi1", r#"{"timing":"cta:16","vrr":{"kind":"freesync","min_hz":48,"max_hz":60}}"#, &[]);
    assert_eq!(sync.last().unwrap(), "FreeSync: On");
}

/// Runs on until the screen's rows satisfy `want`, at most 8 s.
fn follow(k: &mut Keys, want: impl Fn(&[String]) -> bool) -> Vec<String> {
    for _ in 0..16 {
        k.go("wait 500");
        let now = rows(k);
        if want(&now) {
            return now;
        }
    }
    panic!("the screen did not follow: {:?}", rows(k));
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_screen_follows_the_source_and_changes_nothing() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = boot(&monitor, "hdmi1", r#"{"timing":"cta:16"}"#, &[]);
    enter(&mut k);
    let eeprom = k.run.m.eeprom_data().unwrap();
    open_signal(&mut k);
    assert_eq!(rows(&k).len(), 7);
    k.tap("down", 6);
    assert_eq!(k.focus(), row(6));
    k.tap("ok", 1);
    assert_eq!((k.focus(), rows(&k).len()), (row(6), 7), "a row does nothing");
    // A change the firmware does not re-lock for: a row appears while the screen is up.
    plug(&mut k, "hdmi1", r#"{"timing":"cta:16","depth":10}"#, &[]);
    let deep = follow(&mut k, |r| r.len() == 8);
    assert_eq!(deep[5], "Depth: 10 bit");
    assert_eq!(k.focus(), row(6), "the focus stays");
    k.tap("down", 1);
    assert_eq!(k.focus(), row(7));
    plug(&mut k, "hdmi1", r#"{"timing":"cta:16"}"#, &[]);
    follow(&mut k, |r| r.len() == 7);
    assert_eq!(k.focus(), row(6), "the focused row went: the last one");
    k.tap("back", 1);
    assert_eq!(k.focus(), row(if signal_in_status() { status_options() - 1 } else { SIGNAL }));
    assert_eq!(k.run.m.eeprom_data().unwrap(), eeprom, "no setting written");
    assert_eq!((features(&k), hooked(&k)), (ALL_STOCK, MENU));
}

/// A new mode and a lost source: stock takes the menu away, and the screen is current when opened again.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_mode_change_and_a_lost_source_close_the_menu() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = boot(&monitor, "dp1", r#"{"timing":"cta:97"}"#, &[]);
    open(&mut k);
    assert_eq!(rows(&k)[1], "Size: 3840 x 2160");
    plug(&mut k, "dp1", r#"{"timing":"cta:16"}"#, &[]);
    k.go("wait 8000");
    assert_eq!(k.byte(menu_keys_support::UI), 0x10, "stock closed the menu");
    // With the menu gone the screen is not read or redrawn any more.
    let held = |k: &Keys| k.run.m.read_memory(symbol("shown"), 4 + ROWS as usize * TEXT).unwrap();
    let before = held(&k);
    plug(&mut k, "dp1", r#"{"timing":"cta:95","format":"ycbcr420"}"#, &[]);
    k.go("wait 8000");
    assert_eq!(held(&k), before);
    plug(&mut k, "dp1", r#"{"timing":"cta:16"}"#, &[]);
    k.go("wait 8000");
    k.tap("ok", 2);
    open(&mut k);
    assert_eq!(rows(&k)[1], "Size: 1920 x 1080");
    k.go("unplug\nwait 6000");
    assert_ne!(k.byte(menu_keys_support::UI), 0x22, "the no-signal screens replace the menu");
    assert!(k.run.passes(30));
    plug(&mut k, "dp1", r#"{"timing":"cta:97"}"#, &[]);
    k.go("wait 20000");
    k.tap("ok", 2);
    open(&mut k);
    assert_eq!(rows(&k)[1], "Size: 3840 x 2160");
    assert!(k.run.answers_ddc());
}

/// Pictures of the screen for a person to look at, into the folder `SIGNAL_OUT`.
#[test]
#[ignore = "full boots; needs the dump, MENU_IMAGES and SIGNAL_OUT"]
fn pictures() {
    let Ok(out) = std::env::var("SIGNAL_OUT") else { return };
    let monitor = skip_unless!(good("fixes"));
    std::fs::create_dir_all(&out).unwrap();
    for (name, port, signal) in [
        ("signal-dp-4k60", "dp1", r#"{"timing":"cta:97"}"#),
        ("signal-hdmi-4k30-hdr10", "hdmi1", r#"{"timing":"cta:95","hdr":"hdr10","colorimetry":"bt2020","depth":10}"#),
    ] {
        let extra: &[(u32, u8)] = if port == "dp1" { &[MISC0_8BIT] } else { &[] };
        let mut k = Keys::power_on(&monitor);
        plug(&mut k, port, signal, extra);
        k.go("wait 95000");
        let log = hook::install(&mut k.run.m, &OsdMap::for_board("dell-up2718q").unwrap()).unwrap();
        k.tap("ok", 2);
        open(&mut k);
        k.go("wait 1000");
        let res = Resources::from_flash(monitor.image.image()).unwrap();
        let mut r = Renderer::new(&res, 3840, 2160, 0);
        r.for_map(&OsdMap::for_board("dell-up2718q").unwrap());
        r.play(&log.entries(), &mut |_, _, _| {});
        std::fs::write(format!("{out}/{name}.png"), dump::canvas_png(&r.canvas, None)).unwrap();
    }
}
