//! The live build says what the backlight does now, on the Backlight screen and in the status: `custom_menu_zones.rs` shows
//! that it is so. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_support;
mod custom_menu_message_support;
mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_osd::log::{Entry, OsdLog};
use emu_osd::{OsdMap, hook};
use emu_testkit::skip_unless;

const SDR: &str = r#"{"timing":"cta:97"}"#;
/// Status byte 15: every zone is asked full; the Dimming row is not on Auto.
const UNIFORM: u8 = 64;
const DIMMING_SET: u8 = 128;

/// What the Backlight screen shows of dimming, opened anew, and the status bits.
fn shown(k: &mut Keys, log: &OsdLog) -> (String, String, u8) {
    home(k);
    open_screen(k, BACKLIGHT);
    k.go("wait 1000");
    let entries = log.entries();
    let last = |start: &str| {
        let mut texts = entries.iter().filter_map(|e| match e {
            Entry::Draw(d) => d.text.as_deref(),
            _ => None,
        });
        texts.rfind(|t| t.starts_with(start)).unwrap_or_default().to_owned()
    };
    let out = (last("Dimming: "), last("Zones: "));
    leave_screen(k, BACKLIGHT);
    (out.0, out.1, status(k).backlight)
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_dimming_row_and_the_status_tell_what_is_in_force() {
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    let log = hook::install(&mut k.run.m, &OsdMap::for_board("dell-up2718q").unwrap()).unwrap();
    let want = |a: &str, b: &str, bits| (format!("Dimming: {a}"), format!("Zones: {b}"), bits);
    assert_eq!(shown(&mut k, &log), want("Auto (uniform)", "all full", UNIFORM), "Reference");
    let press = |k: &mut Keys| {
        home(k);
        open_screen(k, BACKLIGHT);
        select(k, DIMMING);
        leave_screen(k, BACKLIGHT);
    };
    press(&mut k);
    assert_eq!(shown(&mut k, &log), want("On", "moving", DIMMING_SET), "On by hand");
    press(&mut k);
    assert_eq!(shown(&mut k, &log), want("Uniform", "all full", UNIFORM | DIMMING_SET), "Uniform by hand");
    press(&mut k);
    mode_to(&mut k, 3);
    assert_eq!(shown(&mut k, &log), want("Auto (on)", "moving", 0), "Reference zoned");
    mode_to(&mut k, 2);
    plug(&mut k, SDR, &[]);
    k.go("wait 20000");
    assert_eq!(shown(&mut k, &log), want("Auto (SDR, stock)", "SDR, stock", 0), "Reference, but an SDR picture");
}

/// The third sign, the one that also shows on a monitor: what the zone step in the interrupt did last, not what the settings say.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_last_zone_step_reports_itself() {
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    let step = |k: &mut Keys| {
        let saved = k.run.m.snapshot();
        k.run.m.cpu.next_event = u64::MAX;
        k.run.m.write_memory(0x46_BA05, &[1, 1]).unwrap(); // on, and a frame is due
        k.run.m.call(0x23_E096, &[], &[], 5_000_000).unwrap(); // stock's backlight update
        let full = k.word_at(symbol("zones_full"));
        k.run.m.restore(&saved).unwrap();
        full
    };
    assert_eq!(step(&mut k), 1, "Reference");
    assert_eq!(command(&mut k, 8, &[4, 1])[1], 0, "Dimming On");
    poke(&mut k, symbol("zones_full"), 1);
    assert_eq!(step(&mut k), 0);
    poke(&mut k, symbol("zones_full"), 1);
    assert_eq!(command(&mut k, 7, &[0])[11] & 4, 4, "in the answer");
}
