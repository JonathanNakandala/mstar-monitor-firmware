//! The stock-fault fixes as run-time hooks of the Custom menu block, and its two options (overscan, pixel
//! compensation). Each behaviour is shown with the block loaded and as stock is without it. Set `MENU_IMAGES` to the
//! folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_fix_sites;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_fix_sites::*;
use custom_menu_support::*;
use emu_aeon_exec::HookAction;
use emu_testkit::skip_unless;
use std::cell::Cell;
use std::rc::Rc;

/// `fixes.h`: one byte each for DDC, reset, standby, `FreeSync`, overscan.
const FIX_BYTE: u32 = 0x53_3590;
const DDC_BYTE: u32 = FIX_BYTE;
const RESET_BYTE: u32 = FIX_BYTE + 1;
const BRIGHTNESS: u8 = 0x10;
const MANAGER: u8 = 0xEA;
const SKIP: u16 = 0xFE40;
const O_STANDBY: u32 = 2;
const O_OVERSCAN: u32 = 4;
const O_PIXCOMP: u32 = 5;
const SETTINGS_PTR: u32 = 0x3B_FD70;

/// The stock application with the loader and the manager, but no code copy: no block, so stock behaviour.
fn without() -> Option<Monitor> {
    stack("stock", &[], &[])
}

/// What Get VCP 10 reports after the host sets it to 40 and then to 200.
fn brightness_after_200(k: &mut Keys) -> u16 {
    set(k, BRIGHTNESS, 40);
    set(k, BRIGHTNESS, 200);
    let reply = get(k, BRIGHTNESS);
    u16::from_be_bytes([reply[reply.len() - 2], reply[reply.len() - 1]])
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_fixes_are_hooked_once_the_block_has_loaded() {
    let monitor = skip_unless!(good("stock"));
    let mut early = Keys::power_on(&monitor);
    early.go("plug\nwait 20000");
    assert_eq!(fix_hooked(&early), 0, "inside the loader's 30 s the application is stock");
    let mut k = booted(&monitor);
    assert_eq!(fix_hooked(&k), FIXES);
    assert_eq!(hooked(&k), MENU, "no feature's hook");
    assert_eq!(k.run.m.read_memory(FIX_BYTE, 5).unwrap(), [1, 1, 1, 1, 0]);
    assert_eq!(sites(&mut k), FIXED_SITES);
    assert_eq!(percent(&mut k), (97, 97), "overscan is stock's until chosen");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn without_the_block_the_same_places_behave_as_stock() {
    let monitor = skip_unless!(without());
    let mut k = booted(&monitor);
    assert_eq!(fix_hooked(&k), 0);
    assert_eq!(sites(&mut k), STOCK_SITES);
    assert_ne!(brightness_after_200(&mut k), 40, "stock acts on an out-of-range Set");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn an_out_of_range_set_is_refused_unless_the_fix_is_off() {
    let monitor = skip_unless!(good("stock"));
    let mut k = booted(&monitor);
    assert_eq!(brightness_after_200(&mut k), 40);
    k.run.m.write_memory(DDC_BYTE, &[0]).unwrap();
    assert_ne!(brightness_after_200(&mut k), 40);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn after_fe40_every_fix_passes_through() {
    let monitor = skip_unless!(good("stock"));
    let mut k = booted(&monitor);
    set(&mut k, MANAGER, SKIP);
    assert_eq!(sites(&mut k), STOCK_SITES);
    assert_ne!(brightness_after_200(&mut k), 40);
    assert!(k.run.answers_ddc());
}

/// Stock's erase of both calibration slots, CAL1 and CAL2.
const CAL_ERASE: u32 = 0x20_B91E;

/// How often a Factory Reset over DDC reaches the calibration erase, with the reset fix on or off and factory mode as
/// given.
fn erases_at_reset(monitor: &Monitor, fix: bool, factory: bool) -> u32 {
    let mut k = booted(monitor);
    k.run.m.write_memory(RESET_BYTE, &[u8::from(fix)]).unwrap();
    set(&mut k, BRIGHTNESS, 20);
    k.go("wait 20000");
    if factory {
        let at = k.word_at(SETTINGS_PTR) + 0xC3B;
        let byte = k.byte(at);
        k.run.m.write_memory(at, &[byte | 2]).unwrap();
    }
    let calls = Rc::new(Cell::new(0));
    let seen = Rc::clone(&calls);
    k.run.m.cpu.add_hook(
        CAL_ERASE,
        Box::new(move |_, _| {
            seen.set(seen.get() + 1);
            Ok(HookAction::Run)
        }),
    );
    set(&mut k, 0x04, 1);
    k.go("wait 60000");
    assert_ne!(get(&mut k, BRIGHTNESS).last(), Some(&20), "the reset ran");
    calls.get()
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn factory_reset_keeps_the_calibration_slots_outside_factory_mode() {
    let monitor = skip_unless!(good("stock"));
    assert_eq!(erases_at_reset(&monitor, true, false), 0);
    assert_eq!(erases_at_reset(&monitor, false, false), 1, "as stock");
    assert_eq!(erases_at_reset(&monitor, true, true), 1, "factory mode still erases");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn on_an_application_with_the_fixes_in_flash_nothing_is_hooked_twice() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = booted(&monitor);
    // Reading the fix places here would find neither stock's bytes nor ours: the flash build's.
    assert_eq!(hooked(&k), MENU);
    enter(&mut k);
    open_screen(&mut k, STATUS);
    select(&mut k, status_options());
    let was = k.run.m.read_memory(FIX_BYTE, 4).unwrap();
    select(&mut k, O_STANDBY);
    assert_eq!(k.run.m.read_memory(FIX_BYTE, 4).unwrap(), was, "greyed: in flash");
    assert_eq!(brightness_after_200(&mut k), 40, "the fix in flash acts");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn each_fix_and_option_switches_from_the_menu() {
    let monitor = skip_unless!(good("stock"));
    let mut k = booted(&monitor);
    enter(&mut k);
    open_screen(&mut k, STATUS);
    select(&mut k, status_options());
    for i in 0..4 {
        select(&mut k, i);
        assert_eq!(k.byte(FIX_BYTE + i), 0, "fix {i} off");
        select(&mut k, i);
        assert_eq!(k.byte(FIX_BYTE + i), 1, "fix {i} on");
    }
    select(&mut k, O_STANDBY);
    assert_eq!(sites(&mut k), (false, false, 0, 8, 576_000), "only the standby fix is off");
    select(&mut k, O_STANDBY);
    select(&mut k, O_OVERSCAN);
    assert_eq!(k.byte(FIX_BYTE + 4), 0, "greyed with the master off");

    for _ in 0..2 {
        k.tap("back", 1);
        k.go("wait 500");
    }
    select(&mut k, MASTER);
    open_screen(&mut k, STATUS);
    select(&mut k, status_options());
    assert_eq!(pixcomp_bits(&mut k), (false, false));
    select(&mut k, O_OVERSCAN);
    assert_eq!(hooked(&k) & OVERSCAN, OVERSCAN);
    assert_eq!(percent(&mut k), (100, 100));
    select(&mut k, O_PIXCOMP);
    assert_eq!(pixcomp_bits(&mut k), (true, true));
    select(&mut k, O_OVERSCAN);
    assert_eq!(percent(&mut k), (97, 97));
    select(&mut k, O_OVERSCAN);
    assert!(k.run.passes(20) && k.run.answers_ddc());

    set(&mut k, MANAGER, SKIP);
    assert_eq!(pixcomp_bits(&mut k), (false, false), "FE40 turns compensation off");
    assert_eq!(percent(&mut k), (97, 97), "and the overscan hook passes through");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn back_to_stock_drops_the_options_and_keeps_the_fixes() {
    let monitor = skip_unless!(good("stock"));
    let mut k = booted(&monitor);
    enter(&mut k);
    select(&mut k, MASTER);
    open_screen(&mut k, STATUS);
    select(&mut k, status_options());
    select(&mut k, O_OVERSCAN);
    select(&mut k, O_PIXCOMP);
    for _ in 0..2 {
        k.tap("back", 1);
        k.go("wait 500");
    }
    select(&mut k, BACK_TO_STOCK);
    assert_eq!(pixcomp_bits(&mut k), (false, false));
    assert_eq!(percent(&mut k), (97, 97));
    assert_eq!(sites(&mut k), FIXED_SITES);
}
