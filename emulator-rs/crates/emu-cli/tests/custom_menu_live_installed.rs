//! A stored calibration on a whole flash image with the live menu in copy B, as `fwtool calibration` builds it: from a power-on, with nothing sent and nothing unlocked. Set `CAL_BASE` to the image as installed and
//! `CAL_IMAGE` to the same image with the calibration in copy A; `CAL_FACTORY`, for one test, to the 3,978 bytes of the
//! monitor's factory table (from a backup of its EEPROM). That table and its CRC belong to one monitor: no
//! message here prints them, nor the CRC of a block that names it. The other tests put the emulator's own unit in.
//! Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_cube_support;
mod custom_menu_live_installed_support;
mod custom_menu_live_stored_support;
mod custom_menu_live_support;
mod custom_menu_message_support;
mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_sleep_support/mod.rs"]
mod safe_loader_sleep_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_live_cube_support::*;
use custom_menu_live_installed_support::*;
use custom_menu_live_stored_support::*;
use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_machine::ScratchFlash;
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, Wake, live, wake};

const FACTORY_AT: usize = 0x8707;

#[test]
#[ignore = "full boots; needs CAL_BASE and CAL_IMAGE"]
fn every_mode_comes_from_flash_without_a_message() {
    let image = skip_unless!(Installed::load());
    let block = image.block();
    let mut k = custom_with(&image.with(&[(0, &image.copy_with(&block))]), HDR10, &[]);
    let flash = k.run.m.attach_spi_nor().unwrap();
    let stock = stock_identity(&k);
    let tables = tables_of(&image, &stock);
    assert!(tables[0] != stock && tables[1] != stock && tables[0] != tables[1], "three tables apart");
    assert_eq!(features(&k).hdr, 0, "a start is stock HDR");
    holds(&k, &stock, "stock HDR");
    let mut stored = Vec::new();
    for mode in MODES_STORED {
        mode_to(&mut k, mode);
        shows(&k, mode, COPY_A_USED, &block, &tables, "first");
        stored.push(picture(&mut k, |k| again(k, mode)));
        shows(&k, mode, COPY_A_USED, &block, &tables, "again");
    }
    mode_to(&mut k, 0);
    holds(&k, &stock, "stock mode");
    assert_eq!(k.word_at(symbol("live_applied")), 0, "stock's tables stand");
    for mode in [2, 4, 3] {
        mode_to(&mut k, mode);
        plug(&mut k, SDR, &[]);
        k.go("wait 20000");
        plug(&mut k, HDR10, &[]);
        k.go("wait 20000");
        shows(&k, mode, COPY_A_USED, &block, &tables, "SDR and back");
    }
    healthy(&mut k, "after all modes");
    assert!(flash.log().is_empty(), "no flash write");
    // The registers and the PQ table are those of the same data sent by message, which is what was measured.
    let mut k = armed_in(&image.with(&[]), 2);
    for (mode, from_flash) in MODES_STORED.into_iter().zip(&stored) {
        mode_to(&mut k, mode);
        let without = picture(&mut k, |k| again(k, mode));
        assert!(without.0 != from_flash.0 || without.1 != from_flash.1, "mode {mode}: the data changes the picture");
    }
    mode_to(&mut k, 2);
    if state(&k) == DISARMED {
        arm(&mut k);
    }
    send_with_tables(&mut k, &block, &[tables[0].clone(), tables[1].clone()]);
    for (mode, from_flash) in MODES_STORED.into_iter().zip(&stored) {
        mode_to(&mut k, mode);
        same(&picture(&mut k, |k| again(k, mode)), from_flash, &format!("mode {mode}, sent against stored"));
    }
}

#[test]
#[ignore = "full boots; needs CAL_BASE and CAL_IMAGE"]
fn it_is_there_again_after_sleep_and_wake() {
    let image = skip_unless!(Installed::load());
    let block = image.block();
    for (how, mode) in [(How::PowerKey, 2), (How::Ddc(5, 0), 3), (How::Unplug, 4)] {
        let mut monitor = image.with(&[(0, &image.copy_with(&block))]);
        let mut k = custom_with(&monitor, HDR10, &[]);
        let tables = tables_of(&image, &stock_identity(&k));
        mode_to(&mut k, mode);
        shows(&k, mode, COPY_A_USED, &block, &tables, "before");
        let mut run = k.run;
        assert!(live(&mut run, how, 2_000, 150_000).standby_at.is_some(), "{how:?}: no standby");
        monitor.power_off(&run);
        let (woken, booted) = wake(&monitor, Wake::by(0xC));
        assert!(booted.crc && booted.patcher, "{how:?}");
        let mut k = Keys::drive(woken);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        assert_eq!(features(&k), ALL_STOCK, "{how:?}: a wake is a start: stock");
        k.tap("ok", 2);
        enter(&mut k);
        select(&mut k, MASTER);
        mode_to(&mut k, mode);
        shows(&k, mode, COPY_A_USED, &block, &tables, &format!("after {how:?}"));
        healthy(&mut k, "after wake");
    }
}

/// `CAL_IMAGE_START`: the image built with `--start reference`.
#[test]
#[ignore = "full boots; needs CAL_BASE and CAL_IMAGE_START"]
fn it_starts_and_wakes_in_reference_without_a_key() {
    let image = skip_unless!(Installed::load_from("CAL_IMAGE_START"));
    let block = image.block();
    for how in [How::PowerKey, How::Ddc(5, 0), How::Unplug] {
        let mut monitor = image.with(&[(0, &image.copy_with(&block))]);
        // The emulator's EEPROM has Smart HDR on Vivid. Choosing Reference once sets that.
        let mut chosen = custom_with(&monitor, HDR10, &[]);
        let tables = tables_of(&image, &stock_identity(&chosen));
        mode_to(&mut chosen, 2);
        monitor.power_off(&chosen.run);
        let mut k = Keys::power_on(&monitor);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        shows(&k, 2, COPY_A_USED, &block, &tables, "after the start");
        healthy(&mut k, "after the start");
        let mut run = k.run;
        assert!(live(&mut run, how, 2_000, 150_000).standby_at.is_some(), "{how:?}: no standby");
        monitor.power_off(&run);
        let (woken, booted) = wake(&monitor, Wake::by(0xC));
        assert!(booted.crc && booted.patcher, "{how:?}");
        let mut k = Keys::drive(woken);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        shows(&k, 2, COPY_A_USED, &block, &tables, &format!("after {how:?}"));
        healthy(&mut k, "after wake");
    }
}

#[test]
#[ignore = "full boots; needs CAL_BASE and CAL_IMAGE"]
fn a_bad_copy_never_stops_the_monitor_and_a_good_one_wins() {
    let image = skip_unless!(Installed::load());
    for Case { name, copies, source, wanted, tables_used, page_state, why } in cases(&image) {
        let copies: Vec<(usize, &[u8])> = copies.iter().map(|(at, c)| (*at, c.as_slice())).collect();
        let mut k = custom_with(&image.with(&copies), HDR10, &[]);
        healthy(&mut k, name);
        let stock = stock_identity(&k);
        let mut tables = tables_of(&image, &stock);
        if !tables_used {
            tables = std::array::from_fn(|_| stock.clone());
        }
        for mode in MODES_STORED {
            mode_to(&mut k, mode);
            if source == 0 {
                assert_eq!(
                    (k.word_at(symbol("source")), k.word_at(symbol("live_applied"))),
                    (0, 0),
                    "{name}: no data in force"
                );
                holds(&k, &stock, name);
            } else {
                shows(&k, mode, source, &wanted, &tables, name);
            }
        }
        arm(&mut k);
        let page = stored_page(&mut k);
        assert_eq!((page.state, page.why), (page_state, why), "{name}");
        healthy(&mut k, name);
        eprintln!("{name}: as documented");
    }
}

#[test]
#[ignore = "full boots; needs CAL_BASE and CAL_IMAGE"]
fn a_message_goes_over_the_stored_data_and_dropping_it_brings_that_back() {
    let image = skip_unless!(Installed::load());
    let block = image.block();
    let mut k = custom_with(&image.with(&[(0, &image.copy_with(&block))]), HDR10, &[]);
    let stock = stock_identity(&k);
    let tables = tables_of(&image, &stock);
    mode_to(&mut k, 2);
    arm(&mut k);
    let mut sent = block.clone();
    sent[64 + 8] ^= 0x10; // one matrix value of Reference; the tables stay the stored ones
    let sent = seal(sent);
    update(&mut k, ACTIVE_DATA, &block, &sent);
    k.go("wait 8000");
    assert!(in_force(&k, LIVE, &sent), "the message is in force");
    holds(&k, &tables[0], "with the stored table");
    assert_eq!(command(&mut k, DROP, &[])[1], 0);
    k.go("wait 20000");
    assert!(in_force(&k, COPY_A_USED, &block), "the stored data again");
    holds(&k, &tables[0], "after drop");
    // Back to stock, in the menu; then the mode again.
    home(&mut k);
    select(&mut k, BACK_TO_STOCK);
    k.go("wait 20000");
    assert_eq!((features(&k).hdr, k.word_at(symbol("live_applied"))), (0, 0), "Back to stock");
    holds(&k, &stock, "Back to stock");
    healthy(&mut k, "Back to stock");
    home(&mut k);
    if features(&k).master == 0 {
        select(&mut k, MASTER);
    }
    mode_to(&mut k, 3);
    assert!(in_force(&k, COPY_A_USED, &block), "the mode chosen again");
    holds(&k, &tables[1], "the mode chosen again");
}

/// The copy exactly as it will be written, on an EEPROM that holds this monitor's own factory table, and on one that
/// differs in one byte.
#[test]
#[ignore = "full boots; needs CAL_BASE, CAL_IMAGE and CAL_FACTORY"]
fn the_tables_are_taken_on_their_own_monitor_only() {
    let image = skip_unless!(Installed::load());
    let Ok(path) = std::env::var("CAL_FACTORY") else {
        eprintln!("skipped: no CAL_FACTORY");
        return;
    };
    let factory = emu_core::dump::read(path).unwrap();
    assert_eq!(factory.len(), 0xF8A);
    let as_written = image.copy[..LENGTH].to_vec();
    for ours in [true, false] {
        let mut monitor = image.with(&[(0, &image.copy)]);
        monitor.eeprom[FACTORY_AT..FACTORY_AT + factory.len()].copy_from_slice(&factory);
        if !ours {
            monitor.eeprom[FACTORY_AT + 100] ^= 1;
        }
        let mut k = custom_with(&monitor, HDR10, &[]);
        let stock = stock_identity(&k);
        let tables = if ours { tables_of(&image, &stock) } else { std::array::from_fn(|_| stock.clone()) };
        for mode in MODES_STORED {
            mode_to(&mut k, mode);
            shows(&k, mode, COPY_A_USED, &as_written, &tables, if ours { "this monitor" } else { "another one" });
        }
        healthy(&mut k, "the copy as written");
    }
}
