//! The Custom menu's settings over the live build's channel (`firmware/livecal/settings.c`): the same setters as the
//! rows, main loop only, nothing saved, and reads that change nothing. Set `MENU_IMAGES` to the folder holding `fixes.bin`.
//! Emulator only.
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

use std::cell::Cell;
use std::rc::Rc;

use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_aeon_exec::HookAction;
use emu_aeon_exec::spr::SR;
use emu_aeon_exec::tick::SR_TEE;
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, Wake, live, wake};

const SDR: &str = r#"{"timing":"cta:97"}"#;
const GET: u8 = 7;
const SET: u8 = 8;
/// Settings by number, with the screen (0: home) and row of each and how many values it has.
const MODE: u8 = 0;
const TONE_SET: u8 = 1;
const LOOK_SET: u8 = 3;
const DIMMING_SET: u8 = 4;
const ROWS: [(u8, u32, u32, u8); 5] = [
    (2, HDR_SCREEN, HLG, 2),
    (4, BACKLIGHT, DIMMING, 3),
    (5, BACKLIGHT, RESPONSE, 3),
    (6, BACKLIGHT, HIGHLIGHTS, 3),
    (TONE_SET, HDR_SCREEN, TONE, 3),
];
/// Bits of page 0's bytes 11 and 12.
const F_HDR: u8 = 1;
const F_FAST: u8 = 8;
const LS_UNIFORM: u8 = 64;
/// Stock's call of the DDC/CI parser, which the block takes over.
const DDC_CALL: u32 = 0x21_0643;

fn page(k: &mut Keys, which: u8) -> Vec<u8> {
    let reply = command(k, GET, &[which]);
    assert_eq!((reply.len(), reply[1], reply[2]), (16, 0, 0xE0 | which), "{reply:02x?}");
    reply
}

fn chosen(k: &mut Keys) -> [u8; 7] {
    page(k, 0)[3..10].try_into().unwrap()
}

/// The answer's error; the answer must agree with a read of its own.
fn put(k: &mut Keys, setting: u8, value: u8) -> u8 {
    let reply = command(k, SET, &[setting, value]);
    assert_eq!(page(k, 0)[3..10], reply[3..10], "setting {setting} = {value}");
    reply[1]
}

/// The registers, the EEPROM, the features and stock's Smart HDR.
fn everything(k: &mut Keys) -> (Vec<Vec<u8>>, Vec<u8>, Features, u64, u8) {
    let banks = (0..=255).map(|bank| scaler(k, bank)).collect();
    let smart = k.byte(k.word_at(safe_loader_sleep_support::SETTINGS_PTR) + 0xC3C);
    (banks, k.run.m.eeprom_data().unwrap(), features(k), hooked(k), smart)
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_mode_chosen_by_message_is_the_mode_chosen_at_the_menu() {
    let monitor = skip_unless!(live_build());
    let mut k = armed_in(&monitor, 2);
    let eeprom = k.run.m.eeprom_data().unwrap();
    let in_loop = Rc::new(Cell::new((0, 0)));
    let seen = Rc::clone(&in_loop);
    k.run.m.cpu.add_hook(
        DDC_CALL,
        Box::new(move |cpu, _| {
            let (loops, others) = seen.get();
            seen.set(if cpu.sprs.get(SR) & SR_TEE == 0 { (loops, others + 1) } else { (loops + 1, others) });
            Ok(HookAction::Run)
        }),
    );
    let mut by_message = Vec::new();
    for mode in [0, 2, 3, 1, 2] {
        by_message.push(picture(&mut k, |k| assert_eq!(put(k, MODE, mode), 0, "mode {mode}")));
        let now = page(&mut k, 0);
        assert_eq!((now[3], now[15]), (mode, mode | mode << 4), "chosen, on screen, loaded");
        assert_eq!(now[12] & LS_UNIFORM != 0, mode == 2, "mode {mode}");
    }
    let (loops, others) = in_loop.get();
    assert!(loops > 10 && others == 0, "messages are handled with interrupts on: {loops}, {others}");
    k.run.m.cpu.remove_hook(DDC_CALL);
    // Pleasing would make stock save Smart HDR Vivid.
    assert_eq!(put(&mut k, MODE, 4), 5);
    assert_eq!(features(&k).hdr, 2);
    assert!(k.run.m.eeprom_data().unwrap() == eeprom, "nothing was saved");
    // The same steps at the menu. Its row passes Pleasing on the way, so each mode is compared by its last load.
    for (at, mode) in [(1, 2), (2, 3)] {
        mode_to(&mut k, 0);
        let menu = picture(&mut k, |k| mode_to(k, mode));
        same(&by_message[at], &menu, &format!("mode {mode}"));
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn row_and_message_hold_the_same_value_in_both_orders() {
    let mut k = armed_in(&skip_unless!(live_build()), 2); // Smart HDR Normal from here on
    assert_eq!(put(&mut k, MODE, 0), 0);
    k.go("wait 8000");
    for (setting, screen, row, values) in ROWS {
        let read = |k: &mut Keys| chosen(k)[usize::from(setting)];
        for value in 0..values {
            assert_eq!(put(&mut k, setting, value), 0);
            home(&mut k);
            open_screen(&mut k, screen);
            select(&mut k, row); // the row steps on from what the message left
            assert_eq!(read(&mut k), (value + 1) % values, "setting {setting}: message, then row");
            assert_eq!(put(&mut k, setting, value), 0, "setting {setting}: row, then message");
            assert_eq!(read(&mut k), value);
            leave_screen(&mut k, screen);
        }
        assert_eq!(put(&mut k, setting, 0), 0);
    }
    let (state, master) = (features(&k), features(&k).master);
    assert_eq!(state, Features { master, ..ALL_STOCK }, "all back");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn an_open_menu_shows_what_a_message_changed() {
    use emu_osd::log::Entry;
    use emu_osd::{OsdMap, hook};
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    home(&mut k);
    open_screen(&mut k, BACKLIGHT);
    let log = hook::install(&mut k.run.m, &OsdMap::for_board("dell-up2718q").unwrap()).unwrap();
    for (value, text) in [(1, "Dimming: On"), (2, "Dimming: Uniform"), (0, "Dimming: Auto (uniform)")] {
        assert_eq!(put(&mut k, DIMMING_SET, value), 0);
        k.go("wait 1000");
        let entries = log.entries();
        let mut drawn = entries.iter().filter_map(|e| match e {
            Entry::Draw(d) => d.text.as_deref().filter(|t| t.starts_with("Dimming: ")),
            _ => None,
        });
        assert_eq!(drawn.next_back(), Some(text));
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_wrong_message_and_a_read_change_nothing() {
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    put(&mut k, 5, 2);
    let block = |k: &Keys| k.run.m.read_memory(0x53_4000, info()["body_bytes"].as_u64().unwrap() as usize).unwrap();
    let before = everything(&mut k);
    let code = block(&k);
    for which in [0, 1, 0, 1] {
        page(&mut k, which);
    }
    command(&mut k, STATUS_CMD, &[]);
    let dev = (symbol("dev") - 0x53_4000) as usize;
    let changed: Vec<_> = (0..code.len()).filter(|&i| block_differs(&k, &code, i)).collect();
    assert!(changed.iter().all(|&i| (dev + 16..dev + 20).contains(&i)), "a read leaves its time only: {changed:x?}");
    for (args, error) in [
        (&[SET, 7, 0][..], 3),
        (&[SET, 255, 1], 3),
        (&[SET, 0, 5], 3),
        (&[SET, 1, 3], 3),
        (&[SET, 4, 3], 3),
        (&[SET, 6, 255], 3),
        (&[GET, 5], 3),
        (&[SET], 2),
        (&[SET, 4], 2),
        (&[SET, 4, 2, 0], 2),
        (&[GET], 2),
        (&[GET, 0, 0], 2),
        (&[14, 0], 7),
    ] {
        assert_eq!(command(&mut k, args[0], &args[1..])[1], error, "{args:?}");
    }
    let after = everything(&mut k);
    assert!(after.1 == before.1, "EEPROM");
    assert_eq!((after.2, after.3, after.4), (before.2, before.3, before.4));
    let banks: Vec<_> = (0..256).filter(|&b| after.0[b] != before.0[b]).collect();
    assert!(banks.is_empty(), "scaler sub-banks {banks:x?}");
}

fn block_differs(k: &Keys, before: &[u8], at: usize) -> bool {
    k.byte(0x53_4000 + at as u32) != before[at]
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn settings_outlive_a_change_between_hdr_and_sdr_and_end_with_a_sleep() {
    let mut monitor = skip_unless!(live_build());
    let mut k = armed_in(&monitor, 3);
    for (signal, hdr) in [(SDR, false), (HDR10, true), (SDR, false), (HDR10, true)] {
        plug(&mut k, signal, &[]);
        // Set in the middle of the change: Reference zoned, Dimming On, Response Fast; then Reference, Auto.
        for (wait, sets) in [(200, [(MODE, 3), (DIMMING_SET, 1), (5, 2)]), (700, [(MODE, 2), (DIMMING_SET, 0), (5, 2)])]
        {
            k.go(&format!("wait {wait}"));
            for (setting, value) in sets {
                assert_eq!(put(&mut k, setting, value), 0);
            }
        }
        k.go("wait 20000");
        let now = page(&mut k, 0);
        assert_eq!(now[3..10], [2, 0, 0, 1, 0, 2, 0], "hdr {hdr}");
        assert_eq!((now[11] & F_HDR != 0, now[12] & LS_UNIFORM != 0, now[11] & F_FAST), (hdr, hdr, 0));
        assert_eq!(now[15], if hdr { 0x22 } else { now[15] & 0xF0 }, "mode on screen");
    }
    let mut run = k.run;
    assert!(live(&mut run, How::PowerKey, 2_000, 150_000).standby_at.is_some());
    monitor.power_off(&run);
    let mut k = Keys::drive(wake(&monitor, Wake::by(0xC)).0);
    plug(&mut k, HDR10, &[]);
    k.go("wait 95000");
    for message in [[OPCODE, SET, MODE, 2], [OPCODE, SET, DIMMING_SET, 2]] {
        assert!(send(&mut k, &message).is_empty(), "stock's answer to an opcode it does not know");
    }
    assert_eq!(features(&k), ALL_STOCK);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn back_to_stock_by_message_is_every_feature_off_and_the_session_goes_on() {
    let mut k = armed_in(&skip_unless!(live_build()), 2); // Smart HDR Normal from here on
    assert_eq!(put(&mut k, MODE, 0), 0);
    k.go("wait 8000");
    let stock_picture = picture(&mut k, |k| assert_eq!(put(k, MODE, 2), 0));
    for (setting, value) in [(TONE_SET, 2), (2, 1), (LOOK_SET, 2), (DIMMING_SET, 2), (5, 2), (6, 2)] {
        assert_eq!(put(&mut k, setting, value), 0);
    }
    assert_eq!(chosen(&mut k), [2, 2, 1, 2, 2, 2, 2]);
    assert_eq!(command(&mut k, TO_STOCK, &[])[1], 0);
    k.go("wait 8000");
    assert_eq!(chosen(&mut k), [0, 0, 0, 1, 0, 0, 0]);
    assert_eq!(features(&k), Features { master: 1, ..ALL_STOCK });
    same(&picture(&mut k, |k| assert_eq!(put(k, MODE, 2), 0)), &stock_picture, "Reference as at first");
    // What runs here: build 4 from copy A, sequence 2, with the hook groups of the menu in place, Smart HDR Normal, Standard.
    let now = page(&mut k, 1);
    let groups = u32::from_be_bytes(now[9..13].try_into().unwrap());
    assert_eq!((now[3], now[4], &now[5..9], now[13], now[14], now[15]), (4, 0, &[0, 0, 0, 2][..], 0x80, 0, 0));
    assert_eq!(u64::from(groups) & !FIXES, hooked(&k));
}
