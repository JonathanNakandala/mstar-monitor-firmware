//! The live build of the Custom menu (`firmware/livecal`): who may send, what ends a session, the two flash copies
//! and the start mode. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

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

use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_machine::DdcHost;
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, Wake, live, wake};

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn not_armed_it_is_the_plain_menu_but_for_the_peak_of_zoned() {
    let run = |monitor: &Monitor| {
        let mut k = custom_with(monitor, HDR10, &[]);
        let answers: Vec<_> = (0..8).map(|c| send(&mut k, &[OPCODE, c, 0, 0, 0, 0, 0])).collect();
        let pictures = [2, 3, 4].map(|mode| {
            picture(&mut k, |k| {
                hdr_to(k, mode);
                k.go("wait 8000");
            })
        });
        (answers, pictures, hooked(&k), k.run.m.eeprom_data().unwrap())
    };
    let plain = run(&skip_unless!(good("fixes")));
    let ours = run(&skip_unless!(live_build()));
    assert_eq!(ours.0, plain.0, "B5 is stock's unknown opcode");
    assert!(ours.0.iter().all(Vec::is_empty));
    // The live build looks at ten more registers (stages.c). A read selects a sub-bank, which is a write at offset 0.
    let set = |(writes, pq): &Picture| (writes.iter().filter(|w| w.1 != 0).copied().collect(), pq.clone());
    for (i, (a, b)) in ours.1.iter().zip(&plain.1).enumerate() {
        let (mode, mut a, b) = (i + 2, set(a), set(b));
        if mode == 3 {
            // Reference zoned has a higher peak of its own in the live build.
            assert!(a.1 != b.1 && never_above(&b.1, &a.1), "zoned: as the plain menu, or brighter");
            a.1.clone_from(&b.1);
        }
        same(&a, &b, &format!("mode {mode}"));
    }
    assert_eq!(ours.2, plain.2, "hook groups in use");
    assert!(ours.3 == plain.3, "EEPROM");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_format_1_block_means_nothing_here_and_format_2_nothing_to_the_plain_menu() {
    let mut old = b"HDRP\x01\x00\xC4\x07".to_vec();
    let choices = vec![0_u8; 1976];
    old.extend(crc32(&choices).to_le_bytes());
    old.extend(choices);
    let mut k = armed_in(&skip_unless!(stored(&[(COPIES[0], &old)])), 2);
    assert_eq!((status(&mut k).source, status(&mut k).applied), (SOURCE_NONE, false));
    use_build("menu");
    let mut plain = skip_unless!(good("fixes"));
    let load = |monitor: &Monitor| picture(&mut custom_with(monitor, HDR10, &[]), |k| hdr_to(k, 2));
    let empty = load(&plain);
    plain.image.put(COPIES[0], &shaped(defaults(), 2, 5)).unwrap();
    same(&load(&plain), &empty, "the plain menu ignores format 2");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_newer_good_copy_is_used_and_two_broken_ones_give_stock() {
    let old = numbered(shaped(defaults(), 2, 5), 7);
    let new = numbered(shaped(defaults(), 2, 9), 8);
    let broken = |b: &[u8]| {
        let mut b = b.to_vec();
        b[1000] ^= 1;
        b
    };
    let mut none = None;
    for (a, b, source, crc) in [
        (old.clone(), new.clone(), COPY_B_USED, crc_of(&new)),
        (new.clone(), old.clone(), COPY_A_USED, crc_of(&new)),
        (old.clone(), broken(&new), COPY_A_USED, crc_of(&old)),
        (broken(&new), old.clone(), COPY_B_USED, crc_of(&old)),
        (broken(&new), broken(&old), SOURCE_NONE, 0),
        (vec![0xFF; LENGTH], vec![0xFF; LENGTH], SOURCE_NONE, 0),
    ] {
        let mut k = custom_with(&skip_unless!(stored(&[(COPIES[0], &a), (COPIES[1], &b)])), HDR10, &[]);
        let seen = picture(&mut k, |k| hdr_to(k, 2));
        arm(&mut k);
        let now = status(&mut k);
        assert_eq!((now.source, now.crc, now.applied), (source, crc, source != SOURCE_NONE), "{now:?}");
        if source == SOURCE_NONE {
            same(none.get_or_insert_with(|| seen.clone()), &seen, "broken copies against none");
        }
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_end_of_a_session_gives_the_stored_data_back() {
    let block = shaped(defaults(), 2, 5);
    let stored_block = shaped(defaults(), 2, 9);
    let monitor = skip_unless!(stored(&[(COPIES[1], &stored_block)]));
    let mut k = custom_with(&monitor, HDR10, &[]);
    mode_to(&mut k, 2);
    let before = picture(&mut k, |k| again(k, 2));
    let source = |k: &Keys| (state(k), k.word_at(symbol("source")));
    let stored_again = (DISARMED, u32::from(COPY_B_USED));
    let lend = |k: &mut Keys| {
        arm(k);
        update(k, DEFAULTS, &defaults(), &block);
        k.go("wait 8000");
        assert_eq!((status(k).source, status(k).applied), (LIVE, true), "lent");
    };
    // Thirty minutes without a message.
    lend(&mut k);
    let after = picture(&mut k, |k| {
        let at = symbol("dev") + LAST_COMMAND_AT;
        let stamp = k.word_at(at);
        poke(k, at, stamp.wrapping_sub(1_800_000));
    });
    assert_eq!(source(&k), stored_again, "time-out");
    same(&after, &before, "time-out");
    assert!(command(&mut k, STATUS_CMD, &[]).is_empty());
    // SELECT held again.
    lend(&mut k);
    home(&mut k);
    open_dev(&mut k);
    hold(&mut k, "ok", 3500);
    assert_eq!(source(&k), stored_again, "disarmed by hand");
    // B5 05: stock at once.
    lend(&mut k);
    assert_eq!(command(&mut k, TO_STOCK, &[])[1], 0);
    k.go("wait 8000");
    let now = status(&mut k);
    assert_eq!((now.mode, now.source, now.shown, now.applied), (0, COPY_B_USED, false, false), "{now:?}");
    home(&mut k);
    open_dev(&mut k);
    hold(&mut k, "ok", 3500);
    assert_eq!(source(&k), stored_again);
    // The menu's own Back to stock.
    mode_to(&mut k, 2);
    lend(&mut k);
    home(&mut k);
    select(&mut k, BACK_TO_STOCK);
    k.go("wait 8000");
    assert_eq!(source(&k), stored_again, "Back to stock");
    assert_eq!(features(&k), ALL_STOCK);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_sleep_forgets_live_data() {
    for how in [How::PowerKey, How::Ddc(5, 0), How::Ddc(4, 0), How::Unplug] {
        let mut monitor = skip_unless!(live_build());
        let mut k = armed_in(&monitor, 2);
        update(&mut k, DEFAULTS, &defaults(), &shaped(defaults(), 2, 5));
        let mut run = k.run;
        let ended = live(&mut run, how, 2_000, 150_000);
        eprintln!("{how:?}: standby after {:?} ticks", ended.standby_at);
        assert!(ended.standby_at.is_some(), "{how:?}: no standby");
        monitor.power_off(&run);
        let (woken, booted) = wake(&monitor, Wake::by(0xC));
        assert!(booted.crc && booted.patcher, "{how:?}");
        let mut k = Keys::drive(woken);
        k.go("plug\nwait 95000");
        assert_eq!(k.run.manager_phase(), ACTIVE, "{how:?}");
        assert_eq!((state(&k), k.word_at(symbol("source"))), (DISARMED, 0), "{how:?}");
        assert_eq!(features(&k), ALL_STOCK, "{how:?}");
    }
}

/// An erased EEPROM has Smart HDR on Vivid, which Pleasing sits on.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn it_starts_in_the_stored_mode_only_if_that_changes_no_stock_setting() {
    let start = |mode: u8, attempts: Option<[u8; 2]>| {
        let block = starting_in(shaped(defaults(), 4, 5), mode);
        let mut monitor = stored(&[(COPIES[0], &block)]).unwrap();
        if let Some(record) = attempts {
            let first = Keys::boot_to_menu(&monitor); // which writes the record
            monitor.power_off(&first.run);
            monitor.eeprom[RECORD + 4..RECORD + 6].copy_from_slice(&record);
        }
        let mut k = Keys::power_on(&monitor);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        let eeprom = k.run.m.eeprom_data().unwrap();
        (features(&k), k.word_at(symbol("live_applied")) == crc_of(&block), eeprom[0xC3C], k.run.manager_phase())
    };
    skip_unless!(live_build());
    let (now, applied, stock_setting, phase) = start(0, None);
    assert_eq!((now, applied, phase), (ALL_STOCK, false, ACTIVE), "no start mode");
    let started = start(4, None);
    assert_eq!((started.0.master, started.0.hdr, started.1, started.2), (1, 4, true, stock_setting), "Pleasing");
    assert_eq!(start(2, None).0, ALL_STOCK, "Reference needs Smart HDR Normal: not changed, not started");
    // One attempt left in the loader's record: safe mode.
    assert_eq!(start(4, Some([2, 0xFD])).0, ALL_STOCK, "safe mode");
}
