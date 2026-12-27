//! The Backlight screen: each setting is Auto after a start, can be changed only while it can act, and Boost cannot be
//! chosen with Reference. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only.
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

fn press(k: &mut Keys, row: u32) -> [u32; 3] {
    select(k, row);
    features(k).backlight
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn an_sdr_picture_has_no_backlight_setting() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = custom_with(&monitor, r#"{"timing":"cta:97"}"#, &[]);
    open_screen(&mut k, BACKLIGHT);
    for r in [DIMMING, RESPONSE, HIGHLIGHTS] {
        assert_eq!(press(&mut k, r), [0; 3]);
    }
    assert_eq!(hooked(&k), MENU);
    leave_screen(&mut k, BACKLIGHT);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn settings_cycle_and_greyed_ones_stay() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = custom_with(&monitor, HDR10, &[]);
    hdr_to(&mut k, 3); // Reference zoned: Smart HDR Normal is on, the picture is HDR
    k.go("wait 8000");
    open_screen(&mut k, BACKLIGHT);
    assert_eq!(features(&k).backlight, [0; 3], "Auto");
    assert_eq!(press(&mut k, HIGHLIGHTS), [0; 3], "no Boost with Reference");
    assert_eq!(press(&mut k, RESPONSE), [0, 1, 0]);
    assert_eq!(press(&mut k, RESPONSE), [0, 2, 0], "Fast is allowed");
    assert_eq!(press(&mut k, DIMMING), [1, 2, 0]);
    assert_eq!(press(&mut k, DIMMING), [2, 2, 0]);
    assert_eq!(press(&mut k, RESPONSE), [2, 2, 0], "Uniform has no response");
    assert_eq!(press(&mut k, DIMMING), [0, 2, 0]);
    leave_screen(&mut k, BACKLIGHT);
    hdr_to(&mut k, 2); // Reference: Auto is Uniform
    open_screen(&mut k, BACKLIGHT);
    assert_eq!(press(&mut k, RESPONSE), [0, 2, 0], "greyed: the mode's backlight is uniform");
    leave_screen(&mut k, BACKLIGHT);
    hdr_to(&mut k, 0);
    k.go("wait 8000");
    open_screen(&mut k, BACKLIGHT);
    assert_eq!(press(&mut k, HIGHLIGHTS), [0, 2, 1], "stock Normal may boost");
    assert_eq!(press(&mut k, HIGHLIGHTS), [0, 2, 2]);
    leave_screen(&mut k, BACKLIGHT);
    select(&mut k, BACK_TO_STOCK);
    assert_eq!(features(&k), ALL_STOCK);
}
