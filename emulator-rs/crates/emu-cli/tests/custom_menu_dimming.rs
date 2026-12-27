//! The options that change the backlight (the `sdr_dimming` and `led_steps` recipes as part of the Custom menu block): off
//! until chosen, and what the LED driver packet holds with each. In the separate backlight build only. Set `MENU_IMAGES` to the folder holding `fixes.bin`.
//! Emulator only: the emulator's zone statistics are not a picture's.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_support::*;
use emu_aeon_exec::spr::SR;
use emu_aeon_exec::tick::SR_TEE;
use emu_testkit::skip_unless;

const MANAGER: u8 = 0xEA;
const SKIP: u16 = 0xFE40;
const O_SDR_DIM: u32 = 7;
/// The first place each recipe is hooked.
const SDR_SITE: u32 = 0x23_E07E;
const STEPS_SITE: u32 = 0x23_DF99;

/// The stack with the backlight build (`build_custom.py --backlight`) as both code copies.
fn backlight_build() -> Option<Monitor> {
    use_build("menu_bl");
    good("stock")
}

/// Whether the place at `at` still holds stock's bytes.
fn untouched(k: &Keys, stock: &[u8], at: u32) -> bool {
    k.run.m.read_memory(at, 4).unwrap() == stock
}
const O_STEPS: u32 = 8;
/// `sdr_dimming`'s and `led_steps`' choice words.
const SDR_WORD: u32 = 0x53_3560;
const STEPS_WORD: u32 = 0x53_3564;

const ZONES_HERE: usize = 384;
/// SDR brightness 100, and about a third of it (the emulator has no stored brightness).
const FULL_LEVEL: u16 = 20480;
const LOW_LEVEL: u16 = 7577;
const UI_PICTURE: u8 = 0x10;
const UI_MENU: u8 = 0x18;

/// The byte sent to each zone after `updates` LED updates with every zone's statistics at `peak`, as the frame clock
/// makes them (the statistics, the tick flag, `ld_tick`). The machine is put back.
fn sent(k: &mut Keys, peak: u8, level: u16, ui: u8, updates: usize) -> Vec<u8> {
    let saved = k.run.m.snapshot();
    let sr = k.run.m.cpu.sprs.get(SR);
    k.run.m.cpu.sprs.set(SR, sr & !SR_TEE);
    k.run.m.cpu.next_event = u64::MAX;
    k.run.m.write_memory(0x46_E088, &[ui]).unwrap();
    k.run.m.write_memory(0x3B_EA76, &level.to_le_bytes()).unwrap();
    k.run.m.write_memory(0x46_BA05, &[1]).unwrap();
    for _ in 0..updates {
        k.run.m.write_memory(0x8CFC_2000, &[peak; 16 * 64]).unwrap();
        k.run.m.write_memory(0x46_BA06, &[1]).unwrap();
        k.run.m.call(0x23_E096, &[], &[], 5_000_000).unwrap();
    }
    let map = k.run.m.read_memory(0x3B_E6EE, 2 * ZONES_HERE).unwrap();
    let wire = map
        .as_chunks::<2>()
        .0
        .iter()
        .map(|&e| {
            let e = u32::from(u16::from_le_bytes(e));
            k.byte(0x3B_E35A + ((e >> 8) * 16 + (e & 0xFF) - 17) * 2 + 3)
        })
        .collect();
    k.run.m.restore(&saved).unwrap();
    wire
}

/// From the main menu (still open after the boot) to "Fixes and options" with the master on.
fn options(k: &mut Keys) {
    enter(k);
    select(k, MASTER);
    select(k, STATUS);
    select(k, status_options());
}

fn sum(wire: &[u8]) -> u32 {
    wire.iter().map(|&b| u32::from(b)).sum()
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn sdr_dimming_only_lowers_what_is_sent_and_is_off_until_chosen() {
    let monitor = skip_unless!(backlight_build());
    let mut k = booted(&monitor);
    let black = sent(&mut k, 0, FULL_LEVEL, UI_PICTURE, 120);
    let white = sent(&mut k, 255, FULL_LEVEL, UI_PICTURE, 120);
    let at_site = k.run.m.read_memory(SDR_SITE, 4).unwrap();
    assert_eq!(black, white, "stock SDR does not dim");
    eprintln!("stock: {} at the first zone, sum {}", black[0], sum(&black));
    assert!(sum(&black) > 0);
    options(&mut k);
    select(&mut k, O_SDR_DIM);
    assert!(!untouched(&k, &at_site, SDR_SITE));
    assert_eq!(k.word_at(SDR_WORD), 0x5344_4D41, "Accurate");
    let dimmed = sent(&mut k, 0, FULL_LEVEL, UI_PICTURE, 120);
    assert!(dimmed.iter().zip(&black).all(|(d, s)| d <= s), "never above stock");
    assert_eq!(sum(&dimmed), 0, "a black picture's zones go off");
    assert_eq!(sent(&mut k, 255, FULL_LEVEL, UI_PICTURE, 120), white, "a white picture is stock's");
    assert_eq!(sent(&mut k, 0, FULL_LEVEL, UI_MENU, 120), black, "a menu on screen gives the stock backlight");
    set(&mut k, MANAGER, SKIP);
    assert_eq!(k.word_at(SDR_WORD), 0);
    assert_eq!(sent(&mut k, 0, FULL_LEVEL, UI_PICTURE, 120), black, "after FE40");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn fine_steps_send_at_most_one_wire_step_more_and_go_back() {
    let monitor = skip_unless!(backlight_build());
    let mut k = booted(&monitor);
    let stock = sent(&mut k, 255, LOW_LEVEL, UI_PICTURE, 120);
    let at_site = k.run.m.read_memory(STEPS_SITE, 4).unwrap();
    options(&mut k);
    select(&mut k, O_STEPS);
    assert!(!untouched(&k, &at_site, STEPS_SITE));
    assert_eq!(k.word_at(STEPS_WORD), 0x4649_4E31);
    let fine = sent(&mut k, 255, LOW_LEVEL, UI_PICTURE, 120);
    assert!(fine.iter().zip(&stock).all(|(f, s)| *f == *s || *f == s + 1), "at most one step: {fine:?}");
    assert!(fine.iter().all(|&b| b <= 100));
    eprintln!("stock {}, fine {:?}", stock[0], &fine[..26]);
    assert_ne!(fine, stock, "a level between two wire steps");
    select(&mut k, O_STEPS);
    assert_eq!(k.word_at(STEPS_WORD), 0);
    assert_eq!(sent(&mut k, 255, LOW_LEVEL, UI_PICTURE, 120), stock, "Off again");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn sdr_dimming_is_greyed_while_hdr_processing_is_on() {
    let monitor = skip_unless!(backlight_build());
    let mut k = booted(&monitor);
    options(&mut k);
    k.tap("down", O_SDR_DIM as usize);
    assert_eq!(k.focus(), row(O_SDR_DIM));
    k.run.m.write_memory(0x47_3650, &[1]).unwrap();
    k.tap("ok", 1);
    k.go("wait 500");
    assert_eq!(k.word_at(SDR_WORD), 0);
}
