//! "Low latency": frame sync mode 9 only for a 60 Hz picture with stock's frame length, left again when that no longer
//! holds, and not saved. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only: whether mode 9 gives a
//! picture or saves time on the monitor is not known.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_source::*;
use custom_menu_support::*;
use emu_testkit::skip_unless;

/// The main pipe's record.
const PIPE: u32 = 0x48_7C90 + 0x7c;
/// Window groups, 0xa0 apiece.
const GROUPS: u32 = 0x4E_D96C;
/// Port records, 0x60 apiece.
const SOURCES: u32 = 0x3B_EF14;

fn mode(k: &Keys) -> u8 {
    k.byte(PIPE + 0xd)
}

fn replug(k: &mut Keys, signal: &str) {
    k.go("unplug\nwait 20000\nplug");
    plug(k, signal, &[]);
    k.go("wait 30000");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn mode_9_replaces_mode_5_and_only_mode_5() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = custom_with(&monitor, UHD_RB, &[]);
    assert_eq!(mode(&k), 5, "stock's mode for this source");
    assert_eq!(k.byte(PIPE + 0xc), 1);
    select(&mut k, LATENCY);
    assert_eq!((features(&k).lag, mode(&k)), (1, 9), "applied at once");
    assert_eq!(k.byte(PIPE + 0xc), 1, "the frame buffer byte is stock's");
    select(&mut k, LATENCY);
    assert_eq!((features(&k).lag, mode(&k)), (0, 5), "Off is stock");
    select(&mut k, LATENCY);
    assert!(k.run.passes(30) && k.run.answers_ddc());
    // CTA timing (2250 lines, HDMI consoles): waiting, stock's mode.
    replug(&mut k, r#"{"timing":"cta:97"}"#);
    assert_eq!(mode(&k), 5, "CTA timing");
    // 50 Hz and a size that is not a standard one: stock's choice, not ours.
    for signal in [
        r#"{"timing":{"hactive":3840,"vactive":2160,"htotal":4000,"vtotal":2222,"pixel_clock_khz":444440}}"#,
        r#"{"timing":{"hactive":2560,"vactive":1440,"htotal":2720,"vtotal":1481,"pixel_clock_khz":241700}}"#,
    ] {
        replug(&mut k, signal);
        assert_ne!(mode(&k), 9, "{signal}");
        assert_ne!(mode(&k), 5, "{signal}: not stock's 60 Hz standard picture");
    }
    replug(&mut k, UHD_RB);
    assert_eq!(mode(&k), 9, "a source that arrives while the setting is On");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn mode_9_is_left_when_the_gate_stops_holding() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = custom_with(&monitor, UHD_RB, &[]);
    select(&mut k, LATENCY);
    assert_eq!(mode(&k), 9);
    // The source stops being a standard 60 Hz picture with no new detection (stock's flag byte, then the frame length):
    // only the watchdog can see it.
    let flag = GROUPS + 0xa0 * u32::from(k.byte(PIPE + 0x10)) + 0x34;
    k.run.m.write_memory(flag, &[0]).unwrap();
    assert!(k.run.passes(3));
    assert_eq!(mode(&k), 0, "not a picture stock would sync: free running");
    k.run.m.write_memory(flag, &[1]).unwrap();
    assert!(k.run.passes(3));
    assert_ne!(mode(&k), 9, "9 is only ever taken from 5");
    replug(&mut k, UHD_RB);
    assert_eq!(mode(&k), 9);
    let total = SOURCES + 0x60 * u32::from(k.byte(PIPE + 0x1d)) + 0x20;
    k.run.m.write_memory(total, &2250_u16.to_le_bytes()).unwrap();
    assert!(k.run.passes(1));
    let after = mode(&k);
    eprintln!("frame of 2250 lines written under mode 9: mode {after}");
    assert_ne!(after, 9, "a longer frame than stock's leaves mode 9");
    replug(&mut k, UHD_RB);
    assert_eq!(mode(&k), 9);
    set(&mut k, 0xEA, 0xFE40);
    assert_eq!(k.run.manager_phase(), SKIPPED);
    assert_eq!(mode(&k), 5, "left before the calls stop");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn off_after_every_start_and_cleared_by_master_off() {
    let mut monitor = skip_unless!(good("fixes"));
    let mut k = custom_with(&monitor, UHD_RB, &[]);
    select(&mut k, LATENCY);
    select(&mut k, MASTER);
    assert_eq!((features(&k).lag, mode(&k)), (0, 5));
    select(&mut k, MASTER);
    select(&mut k, LATENCY);
    assert_eq!(mode(&k), 9);
    monitor.power_off(&k.run);
    let mut k = Keys::power_on(&monitor);
    plug(&mut k, UHD_RB, &[]);
    k.go("wait 95000");
    assert_eq!((features(&k).lag, mode(&k)), (0, 5));
}
