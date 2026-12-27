//! What the live menu has and the plain one has not: the list of HDR modes, Fast by itself in Reference zoned, stock's own `E7`
//! and the hours on the Status screen. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_support;
mod custom_menu_message_support;
mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use std::collections::BTreeMap;

use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::live_list::{LISTED, mode_row, open};
use custom_menu_support::*;
use emu_osd::log::{Entry, OsdLog};
use emu_osd::{OsdMap, hook};
use emu_testkit::skip_unless;

/// Stock's settings in RAM: the pointer to them, Smart HDR and the seconds of use.
const SETTINGS_PTR: u32 = 0x3B_FD70;
const SMART_HDR: u32 = 0xC3C;
const SECONDS: u32 = 0xC01;
const NORMAL: u8 = 0x80;
const VIVID: u8 = 0x90;

fn smart_hdr(k: &Keys) -> u8 {
    k.byte(k.word_at(SETTINGS_PTR) + SMART_HDR) & 0x90
}

/// The last text drawn that starts with `start`.
fn last(log: &OsdLog, start: &str) -> String {
    let entries = log.entries();
    let mut texts = entries.iter().filter_map(|e| match e {
        Entry::Draw(d) => d.text.as_deref(),
        _ => None,
    });
    texts.rfind(|t| t.starts_with(start)).unwrap_or_default().to_owned()
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_mode_is_taken_from_the_list_and_no_other_is_passed() {
    let mut k = custom_with(&skip_unless!(live_build()), HDR10, &[]);
    let log = hook::install(&mut k.run.m, &OsdMap::for_board("dell-up2718q").unwrap()).unwrap();
    mode_to(&mut k, 3);
    assert_eq!(smart_hdr(&k), NORMAL);
    // Every pair of modes that sit on the same Smart HDR setting: the menu stays, the setting too.
    for mode in [2, 3, 2, 0, 3, 0, 2] {
        open(&mut k);
        k.go("wait 500");
        assert_eq!(marked(&log), vec![features(&k).hdr], "as opened");
        for passed in LISTED {
            // Walking over a row changes nothing.
            let (before, to) = (features(&k).hdr, row(mode_row(passed)));
            while k.focus() != to {
                k.tap("down", 1);
            }
            assert_eq!(features(&k).hdr, before, "only OK chooses");
        }
        select(&mut k, mode_row(mode));
        k.go("wait 3000");
        assert_eq!((features(&k).hdr, smart_hdr(&k)), (mode, NORMAL));
        assert_eq!(k.focus(), row(mode_row(mode)), "the menu stays");
        assert_eq!(marked(&log), vec![mode], "one row is marked");
        leave_screen(&mut k, HDR);
        k.go("wait 1000");
        assert_eq!(last(&log, "HDR: "), format!("HDR: {} >", LIST_TEXT[mode_row(mode) as usize]));
    }
    // Pleasing needs Vivid: stock changes it and closes the menu. And straight back, past nothing.
    mode_to(&mut k, 4);
    assert_eq!(smart_hdr(&k), VIVID);
    mode_to(&mut k, 2);
    assert_eq!(smart_hdr(&k), NORMAL);
    // With Custom features off the row is grey and opens nothing.
    home(&mut k);
    select(&mut k, MASTER);
    select(&mut k, HDR);
    assert_eq!((k.word_at(symbol("screen")), features(&k)), (0, ALL_STOCK));
    assert!(k.run.answers_ddc() && k.run.passes(30));
}

const LIST_TEXT: [&str; 4] = ["Stock", "Reference", "Reference zoned", "Pleasing"];

/// The modes whose rows say "(on)", by the last text drawn for each row.
fn marked(log: &OsdLog) -> Vec<u8> {
    let entries = log.entries();
    let on = |name: &str| {
        let mut rows = entries.iter().filter_map(|e| match e {
            Entry::Draw(d) => d.text.as_deref(),
            _ => None,
        });
        rows.rfind(|t| t.strip_suffix(" (on)").unwrap_or(t) == name).is_some_and(|t| t.ends_with(" (on)"))
    };
    LISTED.into_iter().filter(|&m| on(LIST_TEXT[mode_row(m) as usize])).collect()
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn zoned_is_fast_by_itself_and_the_row_still_decides() {
    const FAST: u8 = 8;
    let mut k = custom_with(&skip_unless!(live_build()), HDR10, &[]);
    let log = hook::install(&mut k.run.m, &OsdMap::for_board("dell-up2718q").unwrap()).unwrap();
    mode_to(&mut k, 3);
    open_screen(&mut k, BACKLIGHT);
    k.go("wait 1000");
    assert_eq!(last(&log, "Response: "), "Response: Auto (Fast)");
    leave_screen(&mut k, BACKLIGHT);
    arm(&mut k);
    let fast = |k: &mut Keys| command(k, 7, &[0])[11] & FAST != 0;
    assert!(fast(&mut k), "zoned, Auto");
    assert_eq!(command(&mut k, 8, &[5, 1])[1], 0, "Response Stock");
    assert!(!fast(&mut k), "zoned, Stock by hand");
    assert_eq!(command(&mut k, 8, &[5, 0])[1], 0, "Auto again");
    assert!(fast(&mut k));
    for (mode, wanted) in [(2, false), (0, false), (4, true)] {
        mode_to(&mut k, mode);
        assert_eq!(fast(&mut k), wanted, "mode {mode}");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn e7_is_stocks_own_whatever_our_mode_is() {
    let ours = skip_unless!(live_build());
    let plain = monitor(app("fixes").unwrap());
    let mut stock = booted(&plain);
    stock.tap("back", 2);
    let mut k = custom_with(&ours, HDR10, &[]);
    for mode in [0, 2, 3] {
        mode_to(&mut k, mode);
        for value in [0, 1, 2] {
            set(&mut stock, 0xE7, value);
            set(&mut k, 0xE7, value);
            assert_eq!(get(&mut k, 0xE7), get(&mut stock, 0xE7), "mode {mode}, after Set {value}");
            assert_eq!(features(&k).hdr, mode, "a Set leaves our mode alone");
        }
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn status_shows_stocks_hours() {
    let mut k = booted(&skip_unless!(live_build()));
    let log = hook::install(&mut k.run.m, &OsdMap::for_board("dell-up2718q").unwrap()).unwrap();
    enter(&mut k);
    let at = k.word_at(SETTINGS_PTR) + SECONDS;
    for (seconds, wanted) in
        [(3_000_u32, "0"), (3_600, "1"), (18_029 * 3_600 + 1_800, "18029"), (u32::MAX - 600, "1193046")]
    {
        k.run.m.write_memory(at, &seconds.to_le_bytes()).unwrap();
        open_screen(&mut k, STATUS);
        k.go("wait 1000");
        assert_eq!(last(&log, "Hours used: "), format!("Hours used: {wanted}"));
        leave_screen(&mut k, STATUS);
        let now = u32::from_le_bytes(k.run.m.read_memory(at, 4).unwrap().try_into().unwrap());
        assert!(now.wrapping_sub(seconds) < 60, "only stock counts: {seconds} became {now}");
    }
}

/// Straight from Pleasing, as the list allows, the scaler ends as it does from the other Reference mode: a load after
/// Vivid's starts from other enable bits, and only the writes that clear them differ. Stock is no such way: it leaves
/// Smart HDR on Vivid.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn reference_straight_from_pleasing_is_the_same_picture() {
    let block = shaped(shaped(defaults(), 2, 5), 3, 9);
    let mut k = custom_with(&skip_unless!(stored(&[(COPIES[1], &block)])), HDR10, &[]);
    // The last value written to each register, and the same banks as they read afterwards.
    let ends = |k: &mut Keys, way: &[u8]| {
        for &mode in &way[..way.len() - 1] {
            mode_to(k, mode);
        }
        let (writes, pq) = picture(k, |k| mode_to(k, way[way.len() - 1]));
        let last: BTreeMap<_, _> = writes.iter().map(|w| ((w.0, w.1, w.3), w.2)).collect();
        (last, pq, [0x10, 0x25, 0x2B, 0x1A, 0x1C].map(|bank| scaler(k, bank)))
    };
    for mode in [2, 3] {
        let direct = ends(&mut k, &[4, mode]);
        let by_other = ends(&mut k, &[4, 5 - mode, mode]);
        let differ: Vec<_> = direct.0.iter().filter(|(at, v)| by_other.0.get(at) != Some(v)).collect();
        assert!(differ.is_empty() && direct.0.len() == by_other.0.len(), "mode {mode}: {differ:?}");
        assert!(direct.1 == by_other.1, "mode {mode}: PQ table");
        assert!(direct.2 == by_other.2, "mode {mode}: registers");
    }
}
