//! The Test patterns screen of the Custom menu block: each pattern starts, ends on a button and leaves the menu where it
//! was, nothing written to the EEPROM; the self-test is entered and left. Set `MENU_IMAGES`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]
#![allow(unused_imports)]

mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_support::*;
use emu_testkit::skip_unless;
use menu_keys_support::UI;

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_pattern_starts_and_ends_and_saves_nothing() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = booted(&monitor);
    // The first menu exit after a boot saves settings in stock firmware too.
    k.tap("back", 1);
    k.go("wait 10000");
    let eeprom = k.run.m.eeprom_data().unwrap();
    k.tap("ok", 2);
    enter(&mut k);
    select(&mut k, PATTERNS);
    let mode = symbol("page_mode");
    for (at, want) in [(0, 1), (1, 2), (2, 3)] {
        for key in ["ok", "back", "down"] {
            k.tap("ok", 1);
            assert_eq!(k.word_at(mode), want, "row {at} runs");
            assert!(!k.shown(row(at)), "the menu is off the screen");
            k.go("wait 3000");
            k.tap(key, 1);
            assert_eq!(k.word_at(mode), 0, "row {at} ended by {key}");
            assert!(k.shown(row(at)) && k.shown(ENTRY), "the menu is back");
            assert_eq!(k.focus(), row(at));
        }
        k.tap("down", 1);
    }
    assert_eq!(k.run.m.eeprom_data().unwrap(), eeprom, "nothing written by the patterns");
    assert_eq!(k.focus(), row(3));
    k.tap("ok", 1);
    k.go("wait 1000");
    assert_eq!(k.byte(UI), 0x16, "the self-test runs");
    for _ in 0..6 {
        k.tap("button1", 1);
        assert_eq!(k.byte(UI), 0x16, "button 1 steps it");
    }
    k.tap("button1", 1);
    k.go("wait 5000");
    assert_eq!(k.byte(UI), 0x10, "the seventh step ends it");
    assert_eq!(k.run.m.eeprom_data().unwrap(), eeprom, "nothing written by the self-test");
    assert!(k.run.answers_ddc() && k.run.passes(30));
}
