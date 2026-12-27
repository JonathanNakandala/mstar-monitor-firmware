//! Others' Firmware row: stock shows the application's version; with the Custom menu block running it also names our
//! build, so the row tells whether the block runs. Needs the dump. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_support::*;
use emu_machine::ScratchFlash;
use emu_osd::log::Entry;
use emu_osd::{OsdMap, hook};
use emu_testkit::skip_unless;

/// The Firmware row of Others and the window that holds its value.
const FIRMWARE_ROW: u32 = 288;
const FIRMWARE_VALUE: u32 = 303;
const RECTS: u32 = 0x46_E644;
const STOCK_TEXT: &str = "M2T102";
/// `CUSTOM_VERSION` of `firmware/menu/menu.h`: 1, and 4 in the live build.
fn custom_text() -> &'static str {
    if info()["symbols"]["live_loads"].is_null() { "M2T102 C1" } else { "M2T102 C4" }
}

fn rect(k: &Keys, id: u32) -> [i32; 4] {
    let b = k.run.m.read_memory(RECTS + 8 * id, 8).unwrap();
    std::array::from_fn(|i| i32::from(i16::from_le_bytes([b[2 * i], b[2 * i + 1]])))
}

/// From the main menu: Others, down to the Firmware row. Every text drawn into the value's window on the way, in order.
fn firmware_texts(k: &mut Keys) -> Vec<String> {
    let log = hook::install(&mut k.run.m, &OsdMap::for_board("dell-up2718q").unwrap()).unwrap();
    others(k);
    k.go("wait 1000");
    let mut steps = 0;
    while k.focus() != FIRMWARE_ROW {
        k.tap("down", 1);
        steps += 1;
        assert!(steps < 12, "no Firmware row in Others: focus {}", k.focus());
    }
    k.go("wait 1000");
    assert!(k.shown(FIRMWARE_VALUE), "the value is shown");
    let at = rect(k, FIRMWARE_VALUE);
    let texts: Vec<String> = log
        .entries()
        .iter()
        .filter_map(|e| match e {
            Entry::Draw(d) if d.kind == 6 && d.rect == at => d.text.clone(),
            _ => None,
        })
        .collect();
    eprintln!("the Firmware value at {at:?}: {texts:?}");
    texts
}

fn all_are(texts: &[String], want: &str) {
    assert!(!texts.is_empty(), "the value was never drawn");
    assert!(texts.iter().all(|t| t == want), "{texts:?}, wanted {want}");
}

#[test]
#[ignore = "full boots; needs the dump"]
fn the_block_adds_its_build_to_the_firmware_row() {
    let monitor = skip_unless!(good("stock"));
    let mut k = booted(&monitor);
    assert_eq!((k.run.manager_phase(), hooked(&k)), (ACTIVE, MENU));
    all_are(&firmware_texts(&mut k), custom_text());
    // The six bytes stock answers `CC` from are as they were.
    assert_eq!(k.run.m.read_memory(0x37_EA2C, 7).unwrap(), b"M2T102\0");
    k.tap("back", 3);
    k.go("wait 8000");
    assert!(k.run.answers_ddc() && k.run.passes(30));
}

#[test]
#[ignore = "full boots; needs the dump"]
fn without_the_block_the_row_is_stock() {
    let plain = monitor(skip_unless!(app("stock")));
    let mut k = booted(&plain);
    all_are(&firmware_texts(&mut k), STOCK_TEXT);
}

/// The whole stack, but before the loader's delay is over: the row still reads as stock.
#[test]
#[ignore = "full boots; needs the dump"]
fn before_the_block_loads_the_row_is_stock() {
    let monitor = skip_unless!(good("stock"));
    let mut k = Keys::power_on(&monitor);
    k.go("plug\nwait 22000");
    k.tap("ok", 2);
    assert_eq!(k.word_at(PAGE_LIST), STOCK_LIST, "stock tables: the block is not there yet");
    all_are(&firmware_texts(&mut k), STOCK_TEXT);
}

#[test]
#[ignore = "full boots; needs the dump"]
fn after_fe40_the_row_is_stock_again() {
    let monitor = skip_unless!(good("stock"));
    let mut k = booted(&monitor);
    k.tap("back", 2);
    k.go("wait 8000");
    set(&mut k, 0xEA, 0xFE40);
    assert_eq!(k.run.manager_phase(), SKIPPED);
    k.tap("ok", 2);
    assert_eq!(k.word_at(PAGE_LIST), STOCK_LIST, "stock tables");
    all_are(&firmware_texts(&mut k), STOCK_TEXT);
}

/// A flash image as it will be written over a chip that holds another (`FLASH_IMAGE` over `FLASH_BASE`, both with the
/// menu in copy A and the live build in copy B): it runs copy B, and copy A if B is damaged or its write stopped.
#[test]
#[ignore = "full boots; needs FLASH_IMAGE and FLASH_BASE, two whole flash images"]
fn a_whole_flash_image_runs_copy_b_and_falls_back_to_a() {
    const AT: usize = 0xA2_0000;
    const SECTOR: usize = 0x1000;
    let read = |name: &str| std::env::var(name).ok().map(|p| emu_core::dump::read(p).unwrap());
    let (Some(new), Some(old)) = (read("FLASH_IMAGE"), read("FLASH_BASE")) else {
        eprintln!("skipped: no FLASH_IMAGE and FLASH_BASE");
        return;
    };
    let written: Vec<usize> =
        (0..new.len()).step_by(SECTOR).filter(|&s| new[s..s + SECTOR] != old[s..s + SECTOR]).collect();
    assert!(written.iter().all(|s| (AT..AT + 0x1_0000).contains(s)), "only copy B: {written:x?}");
    let length = u32::from_le_bytes(new[AT + 0x10..AT + 0x14].try_into().unwrap()) as usize;
    let last = AT + 0x20 + length - 1;
    let flipped = |at: usize| {
        let mut image = new.clone();
        image[at] ^= 1;
        image
    };
    // The write stopped while sector number `n` was erased: those before it are new, those after it old.
    let stopped = |n: usize| {
        let mut image = old.clone();
        for &s in &written[..n] {
            image[s..s + SECTOR].copy_from_slice(&new[s..s + SECTOR]);
        }
        image[written[n]..written[n] + SECTOR].fill(0xFF);
        image
    };
    let cases = [
        ("whole", new.clone(), "M2T102 C4"),
        ("header damaged", flipped(AT), "M2T102 C1"),
        ("first code byte damaged", flipped(AT + 0x20), "M2T102 C1"),
        ("middle damaged", flipped(AT + 0x20 + length / 2), "M2T102 C1"),
        ("last byte damaged", flipped(last), "M2T102 C1"),
        ("stopped in the first sector", stopped(0), "M2T102 C1"),
        ("stopped in the second sector", stopped(1), "M2T102 C1"),
        ("stopped halfway", stopped(written.len() / 2), "M2T102 C1"),
        ("stopped in the last sector", stopped(written.len() - 1), "M2T102 C1"),
    ];
    std::thread::scope(|threads| {
        for (what, image, want) in &cases {
            threads.spawn(move || {
                let mut k = booted(&monitor(ScratchFlash::new(image).unwrap()));
                assert_eq!(k.run.manager_phase(), ACTIVE, "{what}");
                let texts = firmware_texts(&mut k);
                assert!(!texts.is_empty() && texts.iter().all(|t| t == want), "{what}: {texts:?}, wanted {want}");
                eprintln!("{what}: {want}");
            });
        }
    });
}
