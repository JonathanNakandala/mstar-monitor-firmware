//! The Custom menu block under the manager and the fail-safe loader: the menu walk, the gates, DDC and FE40.
//! Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_support::*;
use emu_testkit::skip_unless;

fn ring(k: &mut Keys, rows: u32) {
    for i in (1..=rows).map(|i| i % rows) {
        k.tap("down", 1);
        assert_eq!(k.focus(), row(i));
        assert!(k.shown(row(i)));
    }
    k.tap("up", 1);
    assert_eq!(k.focus(), row(rows - 1));
    k.tap("down", 1);
    for i in rows..9 {
        assert!(!k.shown(row(i)), "row {i} is hidden");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_screen_is_reached_and_left() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = booted(&monitor);
    assert_eq!((k.run.phase(), k.run.manager_phase(), k.run.which()), (PHASE_RUN, ACTIVE, 'A'));
    assert_eq!(hooked(&k), MENU, "only the menu is hooked");
    assert_ne!(k.word_at(PAGE_LIST), STOCK_LIST, "our tables");
    assert_eq!(k.focus(), 45);
    enter(&mut k);
    assert!(k.shown(ENTRY) && k.shown(LIST) && k.shown(OTHERS_LAST));
    ring(&mut k, 9);
    select(&mut k, PATTERNS);
    assert_eq!(k.focus(), row(0));
    ring(&mut k, 4);
    k.tap("back", 1);
    assert_eq!(k.focus(), row(PATTERNS));
    select(&mut k, STATUS);
    ring(&mut k, status_options() + 1);
    k.tap("ok", 1);
    assert_eq!(k.focus(), row(0), "a status row does nothing");
    k.tap("back", 1);
    assert_eq!(k.focus(), row(STATUS));
    assert!(k.shown(row(7)));
    k.tap("back", 1);
    assert_eq!(k.focus(), ENTRY);
    k.tap("down", 1);
    assert_eq!(k.focus(), OTHERS_FIRST);
    assert!(!k.shown(LIST), "the list is off on a stock row");
    k.tap("up", 1);
    assert_eq!(k.focus(), ENTRY);
    k.tap("back", 1);
    assert_eq!(k.focus(), 117, "Others on the main menu");
    // The main menu previews the Others list: our row is part of it.
    assert_eq!((k.shown(ENTRY), k.shown(OTHERS_LAST)), (true, true));
    assert!(!k.shown(LIST));
    k.tap("up", 1);
    assert_eq!(k.shown(ENTRY), k.shown(OTHERS_LAST), "another main row");
    k.tap("down", 1);
    k.tap("back", 1);
    k.go("wait 8000");
    assert_eq!(features(&k), ALL_STOCK);
    k.tap("ok", 2);
    enter(&mut k);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn features_are_gated_and_hooked_only_when_used() {
    let mut monitor = skip_unless!(good("fixes"));
    let mut k = booted(&monitor);
    enter(&mut k);
    for r in [HDR, LATENCY] {
        select(&mut k, r);
        assert_eq!(features(&k), ALL_STOCK, "row {r} does nothing with the master off");
    }
    open_screen(&mut k, HDR_SCREEN);
    for r in [TONE, HLG, LOOK] {
        select(&mut k, r);
        assert_eq!(features(&k), ALL_STOCK, "HDR screen row {r} does nothing with the master off");
    }
    leave_screen(&mut k, HDR_SCREEN);
    assert_eq!(hooked(&k), MENU);
    select(&mut k, MASTER);
    assert_eq!(features(&k), Features { master: 1, ..ALL_STOCK });
    assert_eq!(hooked(&k), MENU, "master on alone hooks nothing");
    open_screen(&mut k, HDR_SCREEN);
    select(&mut k, TONE);
    assert_eq!(features(&k).tone, 1);
    assert_eq!(hooked(&k), MENU | DDC | LUT | TONE_HOOKS);
    select(&mut k, HLG);
    assert_eq!(features(&k).tone, 0x11);
    leave_screen(&mut k, HDR_SCREEN);
    select(&mut k, LATENCY);
    assert_eq!(features(&k).lag, 1);
    assert_eq!(hooked(&k), MENU | DDC | LUT | TONE_HOOKS | LAG);
    // The first HDR mode turns stock Smart HDR Normal on underneath, and stock then closes the menu.
    live_list::first(&mut k);
    assert_eq!(features(&k).hdr, 2, "Reference is the first step");
    assert_eq!(hooked(&k), MENU | ZONES | DIM_HOOKS | DDC | LUT | TONE_HOOKS | MODES | LAG);
    reopen(&mut k);
    if live_menu() {
        live_list::take(&mut k, 3);
    } else {
        select(&mut k, HDR);
    }
    assert_eq!(features(&k).hdr, 3, "then Reference zoned");
    assert_eq!(k.focus(), row(HDR), "Smart HDR is already Normal: the menu stays");
    select(&mut k, MASTER);
    assert_eq!(features(&k), ALL_STOCK, "master off puts every feature back");
    select(&mut k, MASTER);
    select(&mut k, LATENCY);
    select(&mut k, BACK_TO_STOCK);
    assert_eq!(features(&k), ALL_STOCK);
    select(&mut k, MASTER);
    select(&mut k, LATENCY);
    monitor.power_off(&k.run);
    let mut k = Keys::power_on(&monitor);
    k.go("plug\nwait 95000");
    k.tap("ok", 2);
    assert_eq!(features(&k), ALL_STOCK, "nothing is saved");
    assert_eq!(hooked(&k), MENU);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn ddc_can_only_switch_features_off() {
    let monitor = skip_unless!(good("fixes"));
    if live_menu() {
        return; // E7 is stock's there: custom_menu_live_modes.rs
    }
    let plain = monitor_of_app("fixes");
    let mut stock_run = booted(&plain);
    stock_run.tap("back", 2);
    stock_run.go("wait 5000");
    let mut k = booted(&monitor);
    k.tap("back", 1);
    k.go("wait 5000");
    let unanswered = (get(&mut stock_run, 0xE7), get(&mut stock_run, 0xEF));
    assert_eq!((get(&mut k, 0xE7), get(&mut k, 0xEF)), unanswered, "nothing on: as without the block");
    k.tap("ok", 2);
    enter(&mut k);
    select(&mut k, MASTER);
    open_screen(&mut k, HDR_SCREEN);
    select(&mut k, TONE);
    leave_screen(&mut k, HDR_SCREEN);
    select(&mut k, HDR);
    k.go("wait 5000");
    k.tap("back", 4);
    k.go("wait 8000");
    let on = features(&k);
    assert_eq!((on.hdr, on.tone), (2, 1));
    set(&mut k, 0xE7, 4);
    set(&mut k, 0xEF, 0x12);
    assert_eq!(features(&k), on, "DDC does not turn a feature on or up");
    assert_eq!(get(&mut k, 0xE7).last(), Some(&2));
    assert_eq!(get(&mut k, 0xEF).last(), Some(&1));
    set(&mut k, 0xE7, 0);
    set(&mut k, 0xEF, 0);
    assert_eq!((features(&k).hdr, features(&k).tone), (0, 0));
    assert_eq!(get(&mut k, 0xEF).last(), Some(&0));
    set(&mut k, 0xE7, 1);
    assert_eq!(features(&k).hdr, 0);
}

/// The same application without loader, manager or block.
fn monitor_of_app(name: &str) -> Monitor {
    monitor(app(name).unwrap())
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn fe40_makes_every_hook_pass_through_and_the_next_menu_stock() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = booted(&monitor);
    enter(&mut k);
    select(&mut k, MASTER);
    open_screen(&mut k, HDR_SCREEN);
    select(&mut k, TONE);
    leave_screen(&mut k, HDR_SCREEN);
    select(&mut k, LATENCY);
    k.tap("back", 4);
    k.go("wait 8000");
    set(&mut k, 0xEA, 0xFE40);
    assert_eq!(k.run.manager_phase(), SKIPPED);
    k.tap("ok", 2);
    assert_eq!(k.word_at(PAGE_LIST), STOCK_LIST, "stock tables");
    assert_eq!(u16::from_le_bytes(k.run.m.read_memory(PAGE1_COUNT, 2).unwrap().try_into().unwrap()), 1221);
    others(&mut k);
    k.tap("up", 1);
    assert_eq!(k.focus(), OTHERS_LAST, "Others has its own ring again");
    k.tap("back", 3);
    k.go("wait 8000");
    assert!(k.run.answers_ddc() && k.run.passes(60));
}
