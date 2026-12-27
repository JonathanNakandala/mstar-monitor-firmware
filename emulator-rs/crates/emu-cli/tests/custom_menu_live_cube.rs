//! The live build's 3D table over DDC/CI (`firmware/livecal/cube.c`, `firmware/menu/cal.c`): the built-in tests and a table of our own
//! reach stock's HDR table download; anything cut, wrong or out of range changes nothing; everything sent ends with the
//! session. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only: no pixel is computed, so "loaded" means
//! stock's download records hold the words.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_cube_support;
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
use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_machine::DdcHost;
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, Wake, live, wake};

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_built_in_tests_by_message_and_back() {
    let mut k = ready(&skip_unless!(live_build()));
    let flash = k.run.m.attach_spi_nor().unwrap();
    let eeprom = k.run.m.eeprom_data().unwrap();
    let stock = stock_identity(&k);
    for test in 1..=4 {
        choose(&mut k, test, 0);
        let now = page(&mut k);
        assert_eq!((now.choice, now.reason, now.taken), (test + 1, APPLIED, test + 1), "T{test}: {now:?}");
        assert_eq!(differs(&downloaded(&k), &test_table(&stock, test)), 0, "T{test}");
        assert!(differs(&downloaded(&k), &stock) > 100);
    }
    choose(&mut k, 0, 0);
    let now = page(&mut k);
    assert_eq!((now.choice, now.taken, differs(&downloaded(&k), &stock)), (0, TOOK_STOCK, 0), "off");
    assert!(k.run.m.eeprom_data().unwrap() == eeprom, "no EEPROM write");
    assert!(flash.log().is_empty(), "no flash write");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_whole_table_is_received_checked_and_loaded_in_both_codings() {
    let mut k = ready(&skip_unless!(live_build()));
    let flash = k.run.m.attach_spi_nor().unwrap();
    let eeprom = k.run.m.eeprom_data().unwrap();
    let stock = stock_identity(&k);
    assert_eq!(cube(&mut k, SELECT, &[SENT, 0]), 5, "nothing sent yet");
    let all = mild(&stock, POINTS);
    send_table(&mut k, &all);
    assert_eq!(page(&mut k).flags & F_SENT, F_SENT);
    assert_eq!(differs(&downloaded(&k), &stock), 0, "received is not chosen");
    choose(&mut k, SENT, 0);
    let now = page(&mut k);
    assert_eq!((now.choice, now.reason, now.taken, now.crc), (6, APPLIED, TOOK_SENT, crc32(&bytes(&all))), "{now:?}");
    assert_eq!(differs(&downloaded(&k), &all), 0);
    assert_eq!(commit(&mut k, &bytes(&all)), 0, "a repeated commit");
    // Offsets of 128 a step: the first 300 points' first word, one step down.
    let offsets: Vec<u8> =
        (0..POINTS * 3).map(|i| if i % 3 == 0 && i < 900 && stock[i / 3][0] != 0 { 0xFF } else { 0 }).collect();
    let mut packed = stock.clone();
    for p in packed.iter_mut().take(300).filter(|p| p[0] != 0) {
        p[0] -= 128;
    }
    assert_eq!(begin_cube(&mut k, 1, &offsets), 0);
    put_chunks(&mut k, &chunks(&vec![0; offsets.len()], &offsets));
    assert_eq!(commit(&mut k, &offsets), 0, "packed");
    k.go("wait 8000");
    assert_eq!(differs(&downloaded(&k), &packed), 0, "the chosen table is replaced and loaded again");
    assert!(k.run.m.eeprom_data().unwrap() == eeprom, "no EEPROM write");
    assert!(flash.log().is_empty(), "no flash write");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn cut_wrong_repeated_and_out_of_range_transfers_change_nothing() {
    let mut k = ready(&skip_unless!(live_build()));
    let stock = stock_identity(&k);
    let good = mild(&stock, 40);
    send_table(&mut k, &good);
    choose(&mut k, SENT, 0);
    let base = bytes(&stock);
    let other = bytes(&mild(&stock, 80));
    let held = |k: &mut Keys, what: &str| {
        plug(k, HDR10, &metadata(P3, 1000, 1000, u16::from(what.len() as u8) + 100));
        k.go("wait 20000");
        let now = page(k);
        assert_eq!((now.crc, now.taken), (crc32(&bytes(&good)), TOOK_SENT), "{what}: {now:?}");
        assert_eq!(differs(&downloaded(k), &good), 0, "{what}");
    };
    let parts = chunks(&base, &other);
    // Cut: a chunk missing.
    assert_eq!(begin_cube(&mut k, 0, &other), 0);
    put_chunks(&mut k, &parts[1..]);
    held(&mut k, "during a transfer");
    assert_eq!(commit(&mut k, &other), 6, "cut");
    held(&mut k, "after a cut transfer");
    assert_eq!(commit(&mut k, &other), 1, "the transfer is over");
    // A wrong byte.
    assert_eq!(begin_cube(&mut k, 0, &other), 0);
    put_chunks(&mut k, &parts);
    assert_eq!(cube(&mut k, CUBE_DATA, &chunk(1000, &[1])), 0);
    assert_eq!(commit(&mut k, &other), 6, "wrong byte");
    // Another CRC at the commit than at the begin.
    assert_eq!(begin_cube(&mut k, 0, &other), 0);
    put_chunks(&mut k, &parts);
    assert_eq!(cube(&mut k, CUBE_COMMIT, &[1, 2, 3, 4]), 6, "another CRC");
    // Too far from identity, and a word where the table has padding.
    let padding = stock.iter().position(|p| p[0] == 0).unwrap();
    for (what, at, word) in [("too far", 0, 0x3201_u16), ("padding", padding, 1)] {
        let mut bad = good.clone();
        bad[at][0] = stock[at][0].wrapping_add(word);
        let data = bytes(&bad);
        assert_eq!(begin_cube(&mut k, 0, &data), 0);
        put_chunks(&mut k, &chunks(&base, &data));
        assert_eq!(commit(&mut k, &data), 3, "{what}");
    }
    for (what, at, offset) in [("offset too large", 3, 101_u8), ("offset on padding", 3 * padding, 1)] {
        let mut data = vec![0_u8; POINTS * 3];
        data[at] = offset;
        assert_eq!(begin_cube(&mut k, 1, &data), 0);
        put_chunks(&mut k, &chunks(&vec![0; data.len()], &data));
        assert_eq!(commit(&mut k, &data), 3, "{what}");
    }
    // Out of range and out of place.
    assert_eq!(cube(&mut k, CUBE_DATA, &chunk(0, &[1])), 1, "no begin");
    assert_eq!(begin_cube(&mut k, 2, &other), 3, "no such coding");
    assert_eq!(begin_cube(&mut k, 0, &other), 0);
    assert_eq!(cube(&mut k, CUBE_DATA, &chunk(29_663, &[1, 2])), 3, "past the end");
    assert_eq!(cube(&mut k, CUBE_DATA, &chunk(65_000, &[1])), 3);
    assert_eq!(begin_cube(&mut k, 1, &other), 0);
    assert_eq!(cube(&mut k, CUBE_DATA, &chunk(14_832, &[1])), 3, "past the packed end");
    for (what, value, flags) in [("choice 6", 6, 0), ("flag 2", 1, 2)] {
        assert_eq!(cube(&mut k, SELECT, &[value, flags]), 3, "{what}");
    }
    held(&mut k, "after every refusal");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_table_over_hdr_sdr_input_and_mode_changes() {
    let mut k = ready(&skip_unless!(live_build()));
    let stock = stock_identity(&k);
    let table = mild(&stock, 40);
    // Sent while the source goes to SDR and back.
    let data = bytes(&table);
    let parts = chunks(&bytes(&stock), &data);
    assert_eq!(begin_cube(&mut k, 0, &data), 0);
    plug(&mut k, SDR, &[]);
    put_chunks(&mut k, &parts[..parts.len() / 2]);
    plug(&mut k, HDR10, &[]);
    put_chunks(&mut k, &parts[parts.len() / 2..]);
    assert_eq!(commit(&mut k, &data), 0);
    plug(&mut k, SDR, &[]);
    k.go("wait 20000");
    choose(&mut k, SENT, 0);
    let now = page(&mut k);
    assert!(now.taken != TOOK_SENT && now.reason != APPLIED && now.flags & F_REGISTERS == 0, "SDR: {now:?}");
    let loaded = |k: &mut Keys, what: &str| {
        k.go("wait 20000");
        let now = page(k);
        assert_eq!((now.reason, now.taken), (APPLIED, TOOK_SENT), "{what}: {now:?}");
        assert_eq!(differs(&downloaded(k), &table), 0, "{what}");
    };
    let stock_again = |k: &mut Keys, what: &str| {
        k.go("wait 8000");
        assert_eq!(page(k).taken, TOOK_STOCK, "{what}");
        assert_eq!(differs(&downloaded(k), &stock), 0, "{what}");
    };
    plug(&mut k, HDR10, &[]);
    loaded(&mut k, "HDR");
    // Another input has its own choice: Stock. The port byte is poked, which also ends stock's HDR picture (no source
    // there), so what matters is the choice; coming back, the table is loaded again.
    let port = k.byte(WINDOW0_PORT);
    k.run.m.write_memory(WINDOW0_PORT, &[(port + 1) % 4]).unwrap();
    k.go("wait 8000");
    let now = page(&mut k);
    assert_eq!((now.choice, now.taken), (0, TOOK_STOCK), "another input: {now:?}");
    k.run.m.write_memory(WINDOW0_PORT, &[port]).unwrap();
    loaded(&mut k, "the input back");
    // Under Reference only with the flag.
    assert_eq!(command(&mut k, 8, &[0, 2])[1], 0);
    stock_again(&mut k, "Reference without the flag");
    assert_eq!(page(&mut k).reason, HDR_ROW);
    choose(&mut k, SENT, WITH_MODE);
    loaded(&mut k, "Reference with the flag");
    assert_eq!(command(&mut k, 8, &[0, 3])[1], 0);
    loaded(&mut k, "Reference zoned with the flag");
    assert_eq!(command(&mut k, 8, &[0, 0])[1], 0);
    loaded(&mut k, "stock HDR again");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn every_end_of_a_session_takes_the_table_away() {
    let monitor = skip_unless!(live_build());
    for (name, way) in ways() {
        let mut k = ready(&monitor);
        let stock = stock_identity(&k);
        send_table(&mut k, &mild(&stock, 40));
        choose(&mut k, SENT, 0);
        assert!(differs(&downloaded(&k), &stock) > 0, "{name}");
        way(&mut k);
        k.go("wait 8000");
        if name == "manager's skip" {
            // The block is no longer called: the next download is stock's.
            plug(&mut k, SDR, &[]);
            k.go("wait 20000");
            plug(&mut k, HDR10, &[]);
            k.go("wait 20000");
        }
        assert_eq!(differs(&downloaded(&k), &stock), 0, "{name}: stock's table");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_sleep_forgets_the_table_and_the_choice() {
    for how in [How::PowerKey, How::Ddc(5, 0), How::Unplug] {
        let mut monitor = skip_unless!(live_build());
        let mut k = ready(&monitor);
        let stock = stock_identity(&k);
        send_table(&mut k, &mild(&stock, 40));
        choose(&mut k, SENT, 0);
        let mut run = k.run;
        let ended = live(&mut run, how, 2_000, 150_000);
        assert!(ended.standby_at.is_some(), "{how:?}: no standby");
        monitor.power_off(&run);
        let (woken, booted) = wake(&monitor, Wake::by(0xC));
        assert!(booted.crc && booted.patcher, "{how:?}");
        let mut k = Keys::drive(woken);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        k.tap("ok", 2);
        enter(&mut k);
        select(&mut k, MASTER);
        arm(&mut k);
        let now = page(&mut k);
        assert_eq!((now.choice, now.taken, now.flags & F_SENT, now.crc), (0, TOOK_STOCK, 0, 0), "{how:?}: {now:?}");
        assert_eq!(cube(&mut k, SELECT, &[SENT, 0]), 5);
    }
}

/// The page's two bytes are registers stock itself writes while it sets up HDR, through the accessor that reads them
/// first (its masked write), so reading them there cannot hang.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_download_bits_are_registers_stock_writes_in_hdr() {
    let monitor = skip_unless!(live_build());
    let mut k = ready(&monitor);
    let writes = loads(&mut k, |k| {
        plug(k, SDR, &[]);
        k.go("wait 20000");
        plug(k, HDR10, &[]);
        k.go("wait 20000");
    });
    assert!(!writes.is_empty());
    let mut all = Vec::new();
    let watch = k.run.m.add_watch(0xA020_5E00, 0x200, emu_machine::WATCH_WRITE, emu_machine::WatchAction::Log).unwrap();
    k.run.m.set_watch_cap(8_000_000);
    k.run.m.clear_watch_hits();
    plug(&mut k, SDR, &[]);
    k.go("wait 20000");
    plug(&mut k, HDR10, &[]);
    k.go("wait 20000");
    let mut bank = 0;
    for h in k.run.m.watch_hits().iter().filter(|h| h.id == watch) {
        if h.addr == 0xA020_5E00 {
            bank = h.value.unwrap();
        } else if bank == 0x7A && [4, 8].contains(&(h.addr - 0xA020_5E00)) {
            all.push(h.addr - 0xA020_5E00);
        }
    }
    assert!(all.contains(&4), "7A:02 written by stock");
    assert!(all.contains(&8), "7A:04 written by stock");
    let now = page(&mut k);
    let read = scaler(&mut k, 0x7A);
    assert_eq!((now.flags & F_REGISTERS, now.registers), (F_REGISTERS, [read[2], read[4]]));
    eprintln!("in HDR: 7A:02 = {:02x}, 7A:04 = {:02x}", read[2], read[4]);
}
