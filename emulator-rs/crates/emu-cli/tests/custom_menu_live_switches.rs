//! The test switches as part of the live build's calibration data: they come back after every load of stock's HDR tables,
//! end with their data, and a message by hand replaces them until the next load. Set `MENU_IMAGES` to the folder holding
//! `fixes.bin`. Emulator only.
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

const SIX: u8 = 1;
const ALL: u8 = 15;
const GET: u8 = 7;
const SDR: &str = r#"{"timing":"cta:97"}"#;

/// `block` with switches for the entry of `mode`.
fn switching(mut block: Vec<u8>, mode: u8, on: u8, strength: u8) -> Vec<u8> {
    let at = 32 + 2 * usize::from(mode - 2);
    block[at..at + 2].copy_from_slice(&[on, strength]);
    seal(block)
}

fn now(k: &mut Keys) -> (u8, u8) {
    let s = status(k);
    (s.stages & ALL, s.strength)
}

/// Page 2: the data's three pairs, what is on, the strength, by hand, the mode on screen.
fn page(k: &mut Keys) -> Vec<u8> {
    let reply = command(k, GET, &[2]);
    assert_eq!((reply.len(), reply[1], reply[2]), (16, 0, 0xE2), "{reply:02x?}");
    reply[3..13].to_vec()
}

fn send_block(k: &mut Keys, block: &[u8]) {
    update(k, DEFAULTS, &defaults(), block);
    k.go("wait 8000");
}

/// The registers with a block without switches, and the same switches set by hand.
fn by_hand(monitor: &Monitor, on: u8, strength: u8) -> (Vec<Vec<u8>>, Vec<Vec<u8>>) {
    let mut k = armed_in(monitor, 2);
    send_block(&mut k, &shaped(defaults(), 2, 5));
    let off = switched(&mut k);
    assert_eq!(command(&mut k, STAGES, &[on, strength])[1], 0);
    (off, switched(&mut k))
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_datas_switches_are_on_after_every_load() {
    let monitor = skip_unless!(live_build());
    let (off, on) = by_hand(&monitor, ALL, 40);
    assert_ne!(off, on);
    let zoned = switching(switching(shaped(defaults(), 2, 5), 2, ALL, 40), 3, SIX, 0);
    let mut k = armed_in(&monitor, 2);
    let flash = k.run.m.attach_spi_nor().unwrap();
    let eeprom = k.run.m.eeprom_data().unwrap();
    send_block(&mut k, &zoned);
    let held = |k: &mut Keys, what: &str| {
        k.go("wait 8000");
        assert_eq!(now(k), (ALL, 40), "{what}");
        // 1A:60..6F is the brightness curve itself, which stock changes with the picture: we hold its enable only.
        let read = switched(k);
        let wrong: Vec<_> = (0..4)
            .flat_map(|b| (0..256).map(move |i| (b, i)))
            .filter(|&(b, i)| read[b][i] != on[b][i] && !(b == 1 && (0x60..0x70).contains(&i)))
            .map(|(b, i)| (b, i, read[b][i], on[b][i], off[b][i]))
            .collect();
        assert!(wrong.is_empty(), "{what}: (bank, byte, read, by hand, off) {wrong:?}");
    };
    held(&mut k, "after the commit");
    assert_eq!(page(&mut k), [ALL, 40, SIX, 0, 0, 0, ALL, 40, 0, 2]);
    plug(&mut k, HDR10, &metadata(P3, 1000, 1000, 400));
    held(&mut k, "new metadata");
    plug(&mut k, SDR, &[]);
    k.go("wait 20000");
    assert_eq!(now(&mut k), (0, 50), "SDR");
    plug(&mut k, HDR10, &[]);
    k.go("wait 20000");
    held(&mut k, "HDR again");
    assert!(k.run.m.eeprom_data().unwrap() == eeprom, "messages and reloads wrote no EEPROM");
    mode_to(&mut k, 4);
    assert_eq!(now(&mut k), (0, 50), "Pleasing has none");
    mode_to(&mut k, 3);
    assert_eq!(now(&mut k), (SIX, 50), "zoned has its own");
    mode_to(&mut k, 2);
    held(&mut k, "Reference again");
    assert!(flash.log().is_empty(), "no flash write: {:?}", flash.log());
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_message_by_hand_lasts_until_the_next_load() {
    let monitor = skip_unless!(live_build());
    let mut k = armed_in(&monitor, 2);
    send_block(&mut k, &switching(shaped(defaults(), 2, 5), 2, ALL, 40));
    for (on, strength, shown) in [(0, 0, 50), (SIX, 0, 50), (8, 45, 45)] {
        assert_eq!(command(&mut k, STAGES, &[on, strength])[1], 0);
        k.go("wait 8000");
        assert_eq!(now(&mut k), (on, shown), "by hand, and nothing brings the data's back by itself");
        assert_eq!(page(&mut k)[8], 1, "by hand");
        plug(&mut k, HDR10, &metadata(P3, 1000, 1000, u16::from(100 + on)));
        k.go("wait 20000");
        assert_eq!(now(&mut k), (ALL, 40), "the data's after a load");
        assert_eq!(page(&mut k)[8], 0);
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn lent_switches_go_with_their_data() {
    let stored_block = switching(shaped(defaults(), 2, 9), 2, SIX, 0);
    let monitor = skip_unless!(stored(&[(COPIES[1], &stored_block)]));
    let mut k = custom_with(&monitor, HDR10, &[]);
    mode_to(&mut k, 2);
    k.go("wait 8000");
    assert_eq!(k.word_at(symbol("live_stages")), u32::from(SIX), "stored data's switches need no arming");
    let lent = switching(shaped(defaults(), 2, 5), 2, ALL, 40);
    let arm_and_send = |k: &mut Keys| {
        arm(k);
        send_block(k, &lent);
        assert_eq!(now(k), (ALL, 40), "lent");
    };
    let back = |k: &mut Keys, wanted: u32, what: &str| {
        eprintln!("step: {what}");
        k.go("wait 8000");
        assert_eq!(k.word_at(symbol("live_stages")), wanted, "{what}");
    };
    arm_and_send(&mut k);
    assert_eq!(command(&mut k, DROP, &[])[1], 0);
    back(&mut k, u32::from(SIX), "drop");
    home(&mut k);
    open_dev(&mut k);
    hold(&mut k, "ok", 3500);
    arm_and_send(&mut k);
    home(&mut k);
    open_dev(&mut k);
    hold(&mut k, "ok", 3500);
    back(&mut k, u32::from(SIX), "disarmed by hand");
    arm_and_send(&mut k);
    let at = symbol("dev") + LAST_COMMAND_AT;
    let stamp = k.word_at(at);
    poke(&mut k, at, stamp.wrapping_sub(1_800_000));
    back(&mut k, u32::from(SIX), "time-out");
    // By hand over the stored data, then disarmed: the stored data's again.
    arm(&mut k);
    assert_eq!(command(&mut k, STAGES, &[2, 0])[1], 0);
    home(&mut k);
    open_dev(&mut k);
    hold(&mut k, "ok", 3500);
    back(&mut k, u32::from(SIX), "by hand, disarmed");
    arm(&mut k);
    assert_eq!(command(&mut k, TO_STOCK, &[])[1], 0);
    back(&mut k, 0, "B5 05");
    mode_to(&mut k, 2);
    back(&mut k, u32::from(SIX), "chosen again");
    k.go("wait 8000"); // the menu's own time-out is due about now: not in the middle of the next keys
    home(&mut k);
    select(&mut k, BACK_TO_STOCK);
    back(&mut k, 0, "Back to stock");
    home(&mut k);
    if features(&k).master == 0 {
        select(&mut k, MASTER);
    }
    mode_to(&mut k, 2);
    set(&mut k, 0xEA, 0xFE40);
    back(&mut k, 0, "manager's skip");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_block_with_wrong_switches_is_refused_and_changes_nothing() {
    let monitor = skip_unless!(live_build());
    let good = switching(shaped(defaults(), 2, 5), 2, SIX, 0);
    let mut k = armed_in(&monitor, 2);
    send_block(&mut k, &good);
    let before = switched(&mut k);
    let mut reserved = good.clone();
    reserved[38] = 1;
    let mut later = good.clone();
    later[40] = 1;
    for (what, bad) in [
        ("unknown bit", switching(good.clone(), 2, 16, 0)),
        ("strength 34", switching(good.clone(), 2, 8, 34)),
        ("strength 51", switching(good.clone(), 2, 8, 51)),
        ("no strength", switching(good.clone(), 2, 8, 0)),
        ("strength without its bit", switching(good.clone(), 4, SIX, 40)),
        ("byte 38", seal(reserved)),
        ("byte 40", seal(later)),
    ] {
        assert_eq!(begin_with(&mut k, ACTIVE_DATA, crc_of(&bad)), 0, "{what}");
        for (at, data) in changes(&good, &bad) {
            assert_eq!(command(&mut k, DATA, &chunk(at, &data))[1], 0, "{what}");
        }
        assert_ne!(command(&mut k, COMMIT, &crc_of(&bad).to_be_bytes())[1], 0, "{what}: commit");
        k.go("wait 8000");
        assert_eq!((status(&mut k).crc, now(&mut k)), (crc_of(&good), (SIX, 50)), "{what}");
    }
    // A commit of a block cut short changes nothing either.
    let lent = switching(good.clone(), 2, ALL, 40);
    assert_eq!(begin_with(&mut k, ACTIVE_DATA, crc_of(&lent)), 0);
    assert_ne!(command(&mut k, COMMIT, &crc_of(&lent).to_be_bytes())[1], 0, "no data");
    assert_eq!(switched(&mut k), before);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn stored_switches_come_back_after_a_start_and_a_sleep() {
    let block = starting_in(switching(shaped(defaults(), 4, 5), 4, SIX, 0), 4);
    for how in [How::PowerKey, How::Ddc(5, 0), How::Ddc(4, 0), How::Unplug] {
        let mut monitor = skip_unless!(stored(&[(COPIES[0], &block)]));
        let k = {
            let mut k = Keys::power_on(&monitor);
            plug(&mut k, HDR10, &[]);
            k.go("wait 95000");
            assert_eq!(k.word_at(symbol("live_stages")), u32::from(SIX), "start mode");
            k
        };
        let mut run = k.run;
        let ended = live(&mut run, how, 2_000, 150_000);
        assert!(ended.standby_at.is_some(), "{how:?}: no standby");
        monitor.power_off(&run);
        let (woken, booted) = wake(&monitor, Wake::by(0xC));
        assert!(booted.crc && booted.patcher, "{how:?}");
        let mut k = Keys::drive(woken);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        assert_eq!(k.word_at(symbol("live_stages")), u32::from(SIX), "{how:?}");
    }
}
