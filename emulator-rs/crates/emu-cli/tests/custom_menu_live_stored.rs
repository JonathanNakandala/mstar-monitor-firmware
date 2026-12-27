//! The 3D table that belongs to the calibration data (`firmware/livecal/keep.c`): from the flash copies or by message, with the
//! matrix, curves and switches, under the Reference modes, with no arming. Set `MENU_IMAGES` to the folder holding
//! `fixes.bin`. Emulator only: "loaded" means stock's download records hold the words.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_cube_support;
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
use custom_menu_live_stored_support::*;
use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, Wake, live, wake};
use safe_loader_support::RECORD;

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn each_reference_mode_gets_its_own_stored_table() {
    let stock = skip_unless!(identity_of_stock());
    let ([reference, zoned], packed) = ours(&stock);
    let block = naming(shaped(shaped(defaults(), 2, 5), 3, 7), [Some(&packed[0]), Some(&packed[1])]);
    let monitor = skip_unless!(with_copies(&[(0, &block, [&packed[0], &packed[1]])]));
    let mut k = custom_with(&monitor, HDR10, &[]);
    let flash = k.run.m.attach_spi_nor().unwrap();
    holds(&k, &stock, "stock HDR before any mode");
    for (mode, wanted) in [(2, &reference), (3, &zoned), (4, &stock), (3, &zoned), (0, &stock), (2, &reference)] {
        mode_to(&mut k, mode);
        holds(&k, wanted, &format!("mode {mode}"));
    }
    let eeprom = k.run.m.eeprom_data().unwrap();
    plug(&mut k, SDR, &[]);
    k.go("wait 20000");
    plug(&mut k, HDR10, &[]);
    k.go("wait 20000");
    holds(&k, &reference, "after SDR");
    plug(&mut k, HDR10, &metadata(P3, 1000, 1000, 400));
    k.go("wait 20000");
    holds(&k, &reference, "new metadata");
    let port = k.byte(WINDOW0_PORT);
    k.run.m.write_memory(WINDOW0_PORT, &[(port + 1) % 4]).unwrap();
    k.go("wait 8000");
    k.run.m.write_memory(WINDOW0_PORT, &[port]).unwrap();
    plug(&mut k, HDR10, &[]);
    k.go("wait 20000");
    holds(&k, &reference, "the input back");
    assert!(k.run.m.eeprom_data().unwrap() == eeprom, "no EEPROM write");
    arm(&mut k);
    let now = stored_page(&mut k);
    let wanted = Stored { state: T_HELD, why: [W_OK, W_NO_BLOCK], taken: TOOK_STORED, crc: crc32(&packed[0]) };
    assert_eq!(now, wanted);
    assert!(status(&mut k).applied);
    // Changes of mode without waiting for one another: the last one's table, never the one before.
    // (Pleasing needs stock's Vivid, which only the menu changes.)
    for mode in [3, 2, 0, 2, 3] {
        assert_eq!(command(&mut k, 8, &[0, mode])[1], 0);
    }
    k.go("wait 20000");
    holds(&k, &zoned, "after quick changes");
    assert_eq!(stored_page(&mut k).crc, crc32(&packed[1]));
    assert_eq!(command(&mut k, 8, &[0, 2])[1], 0);
    k.go("wait 8000");
    assert_eq!(command(&mut k, DROP, &[])[1], 0);
    k.go("wait 20000");
    holds(&k, &reference, "after drop");
    assert_eq!(command(&mut k, TO_STOCK, &[])[1], 0);
    k.go("wait 20000");
    holds(&k, &stock, "Back to stock");
    assert!(flash.log().is_empty(), "no flash write");
    // A table for Reference only: zoned shows stock's, not Reference's.
    let one = naming(shaped(defaults(), 2, 5), [Some(&packed[0]), None]);
    let mut k = custom_with(&skip_unless!(with_copies(&[(0, &one, [&packed[0], &packed[1]])])), HDR10, &[]);
    for (mode, wanted) in [(2, &reference), (3, &stock)] {
        mode_to(&mut k, mode);
        holds(&k, wanted, &format!("one table, mode {mode}"));
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn it_is_back_after_start_and_after_sleep_without_a_key() {
    let stock = skip_unless!(identity_of_stock());
    let ([reference, _], packed) = ours(&stock);
    let block = starting_in(naming(shaped(defaults(), 2, 5), [Some(&packed[0]), Some(&packed[1])]), 2);
    for how in [How::PowerKey, How::Ddc(5, 0), How::Unplug] {
        let mut monitor = skip_unless!(with_copies(&[(0, &block, [&packed[0], &packed[1]])]));
        // An erased EEPROM has Smart HDR on Vivid, and a start changes no stock setting: Normal is chosen once.
        let mut chosen = custom_with(&monitor, HDR10, &[]);
        mode_to(&mut chosen, 2);
        monitor.power_off(&chosen.run);
        let mut k = Keys::power_on(&monitor);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        assert_eq!(features(&k).hdr, 2, "started in Reference");
        holds(&k, &reference, "after the start");
        let mut run = k.run;
        let ended = live(&mut run, how, 2_000, 150_000);
        assert!(ended.standby_at.is_some(), "{how:?}: no standby");
        monitor.power_off(&run);
        let (woken, booted) = wake(&monitor, Wake::by(0xC));
        assert!(booted.crc && booted.patcher, "{how:?}");
        let mut k = Keys::drive(woken);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        holds(&k, &reference, &format!("after {how:?}"));
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_copy_that_is_not_whole_is_never_half_applied() {
    let stock = skip_unless!(identity_of_stock());
    let ([table, _], packed) = ours(&stock);
    let block = |n: u8, sequence: u32| numbered(shaped(defaults(), 2, n), sequence);
    let new = naming(block(9, 2), [Some(&packed[0]), Some(&packed[1])]);
    let mut far = table.clone();
    far[0][0] = stock[0][0].wrapping_add(0x3210);
    let far = pack_table(&far, &stock);
    let erased = vec![0xFF_u8; packed[0].len()];
    let mut half = packed[0].clone();
    half[packed[0].len() / 2..].fill(0xFF);
    let good: [&[u8]; 2] = [&packed[0], &packed[1]];
    let alone = |b: Vec<u8>, t: [Vec<u8>; 2], why: u8| (b.clone(), t, b, T_REFUSED, [why, W_NO_BLOCK]);
    let both = |a: &[u8]| [a.to_vec(), packed[1].clone()];
    let only = |e: Option<&[u8]>, z: Option<&[u8]>, app, unit| naming_for(block(9, 2), [e, z], app, unit);
    let singles = [
        ("erased", alone(new.clone(), both(&erased), W_DAMAGED)),
        ("half written", alone(new.clone(), both(&half), W_DAMAGED)),
        ("the zoned table damaged", alone(new.clone(), [packed[0].clone(), erased.clone()], W_DAMAGED + ZONED)),
        ("another application", alone(only(Some(good[0]), None, APP_ID + 1, unit()), both(good[0]), W_APP)),
        ("another monitor", alone(only(Some(good[0]), None, APP_ID, unit() + 1), both(good[0]), W_UNIT)),
        ("too far", alone(naming(block(9, 2), [Some(&far), None]), both(&far), W_TOO_FAR)),
    ];
    for (name, (b, t, data_block, state, why)) in singles {
        let mut k = custom_with(&skip_unless!(with_copies(&[(0, &b, [&t[0], &t[1]])])), HDR10, &[]);
        mode_to(&mut k, 2);
        holds(&k, &stock, name);
        arm(&mut k);
        let now = stored_page(&mut k);
        assert_eq!((now.state, now.why), (state, why), "{name}: {now:?}");
        let status = status(&mut k);
        assert_eq!((status.crc, status.applied), (crc_of(&data_block), true), "{name}: {status:?}");
    }
}

/// Name, the copies, the table on screen, the data in force, page state and reasons.
type Case<'a> = (&'a str, Vec<Copy<'a>>, &'a Table, &'a Vec<u8>, u8, [u8; 2]);

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn of_two_copies_the_newest_whole_one_counts() {
    let stock = skip_unless!(identity_of_stock());
    let (_, packed) = ours(&stock);
    let older_packed = pack_table(&mild(&stock, 100), &stock);
    let older = unpacked(&older_packed, &stock);
    let block = |n: u8, sequence: u32| numbered(shaped(defaults(), 2, n), sequence);
    let new = naming(block(9, 2), [Some(&packed[0]), Some(&packed[1])]);
    let old = naming(block(5, 1), [Some(&older_packed), None]);
    let plain_old = block(5, 1);
    let plain_newer = block(9, 2);
    let erased = vec![0xFF_u8; packed[0].len()];
    let mut half = packed[0].clone();
    half[packed[0].len() / 2..].fill(0xFF);
    let good: [&[u8]; 2] = [&packed[0], &packed[1]];
    let cases: [Case; 4] = [
        (
            "the newer half written, the older whole",
            vec![(0, &old, [&older_packed, &erased]), (1, &new, [&half, good[1]])],
            &older,
            &old,
            T_HELD,
            [W_OK, W_DAMAGED],
        ),
        (
            "the newer damaged, the older without a table",
            vec![(0, &plain_old, [&erased, &erased]), (1, &new, [&erased, good[1]])],
            &stock,
            &plain_old,
            T_NONE,
            [W_OK, W_DAMAGED],
        ),
        (
            "neither whole: the newer without its tables",
            vec![(0, &old, [&erased, &erased]), (1, &new, [&half, good[1]])],
            &stock,
            &new,
            T_REFUSED,
            [W_DAMAGED, W_DAMAGED],
        ),
        (
            "a newer copy without a table beats an older one with its table",
            vec![(0, &old, [&older_packed, &erased]), (1, &plain_newer, [&erased, &erased])],
            &stock,
            &plain_newer,
            T_NONE,
            [1, 1],
        ),
    ];
    for (name, copies, want, data_block, state, why) in cases {
        let mut k = custom_with(&skip_unless!(with_copies(&copies)), HDR10, &[]);
        mode_to(&mut k, 2);
        holds(&k, want, name);
        arm(&mut k);
        let now = stored_page(&mut k);
        assert_eq!((now.state, now.why), (state, why), "{name}: {now:?}");
        assert_eq!(status(&mut k).crc, crc_of(data_block), "{name}");
    }
}

/// One attempt left in the loader's record: safe mode. The data is read, its tables are not.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn safe_mode_takes_no_stored_table() {
    let stock = skip_unless!(identity_of_stock());
    let (_, packed) = ours(&stock);
    let block = naming(shaped(defaults(), 2, 5), [Some(&packed[0]), None]);
    let mut monitor = skip_unless!(with_copies(&[(0, &block, [&packed[0], &packed[1]])]));
    let first = Keys::boot_to_menu(&monitor);
    monitor.power_off(&first.run);
    monitor.eeprom[RECORD + 4..RECORD + 6].copy_from_slice(&[2, 0xFD]);
    let mut k = custom_with(&monitor, HDR10, &[]);
    assert_eq!(k.word_at(symbol("start_flags")) & 1, 1, "safe mode");
    mode_to(&mut k, 2);
    holds(&k, &stock, "safe mode");
    assert_eq!(k.word_at(symbol("live_applied")), crc_of(&block), "the data itself is in force");
}
