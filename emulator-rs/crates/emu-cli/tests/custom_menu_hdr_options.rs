//! Two HDR recipes as hooks of the Custom menu block: Uniformity Compensation kept through HDR entry (an option, stock
//! until chosen) and limited-range RGB expanded in HDR (a fix, no row). Each against stock without the block. Set
//! `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only: registers and settings bytes, not light.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_source::*;
use custom_menu_support::*;
use emu_aeon_exec::spr::SR;
use emu_aeon_exec::tick::SR_TEE;
use emu_testkit::skip_unless;

use menu_keys_support::Keys;

const SETTINGS_PTR: u32 = 0x3B_FD70;
/// Stock's HDR processing is on.
const HDR_STATE: u32 = 0x47_3650;
/// The recipe's option word.
const OPTION: u32 = 0x53_3550;
const O_UNIFORMITY: u32 = 6;
const MANAGER: u8 = 0xEA;
const SKIP: u16 = 0xFE40;
/// Sub-bank `02` of the scaler, as `riu_read_u8` takes it.
const XC_SUB_02: u32 = 0x0290_2F00;
const RGB_LIMITED: &str =
    r#"{"timing":"cta:97","format":"rgb","depth":8,"range":"limited","hdr":"hdr10","colorimetry":"bt2020"}"#;
const RGB_FULL: &str =
    r#"{"timing":"cta:97","format":"rgb","depth":8,"range":"full","hdr":"hdr10","colorimetry":"bt2020"}"#;

/// The stock application with the loader and the manager, but no code copy.
fn without() -> Option<Monitor> {
    stack("stock", &[], &[])
}

/// Marks Uniformity Compensation as wanted and applied in the Standard preset, then lets an HDR source arrive: whether
/// it is still applied.
fn applied_after_hdr_entry(k: &mut Keys) -> bool {
    let settings = k.word_at(SETTINGS_PTR);
    for (at, bit) in [(settings + 0xC3D, 0x02), (settings + 0xC3F, 0x40)] {
        let byte = k.byte(at);
        k.run.m.write_memory(at, &[byte | bit]).unwrap();
    }
    plug(k, HDR10, &[]);
    k.go("wait 60000");
    assert_eq!(k.byte(HDR_STATE), 1, "HDR was entered");
    k.byte(settings + 0xC3F) & 0x40 != 0
}

fn leave_menu(k: &mut Keys) {
    k.tap("back", 4);
    k.go("wait 5000");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn uniformity_stays_in_hdr_only_when_chosen() {
    let monitor = skip_unless!(good("stock"));
    for chosen in [false, true] {
        let mut k = booted(&monitor);
        assert_eq!(hooked(&k) & UNIFORMITY, 0);
        enter(&mut k);
        select(&mut k, MASTER);
        if chosen {
            open_screen(&mut k, STATUS);
            select(&mut k, status_options());
            select(&mut k, O_UNIFORMITY);
            assert_eq!(hooked(&k) & UNIFORMITY, UNIFORMITY);
        }
        leave_menu(&mut k);
        assert_eq!(applied_after_hdr_entry(&mut k), chosen);
    }
    let bare = skip_unless!(without());
    assert!(!applied_after_hdr_entry(&mut booted(&bare)), "stock clears it");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn fe40_drops_the_uniformity_option() {
    let monitor = skip_unless!(good("stock"));
    let mut k = booted(&monitor);
    enter(&mut k);
    select(&mut k, MASTER);
    open_screen(&mut k, STATUS);
    select(&mut k, status_options());
    select(&mut k, O_UNIFORMITY);
    assert_ne!(k.word_at(OPTION), 0);
    set(&mut k, MANAGER, SKIP);
    assert_eq!(k.word_at(OPTION), 0);
}

/// Past the loader's delay with no source yet, so that the signal under test is the first one read.
fn waited(monitor: &Monitor) -> Keys {
    let mut k = Keys::power_on(monitor);
    k.go("wait 95000");
    k
}

/// The input matrix registers (sub-bank `02`: 56, 57, 80 and the nine coefficients at 5a) with `signal` on screen.
fn input_matrix(mut k: Keys, signal: &str) -> Vec<u8> {
    plug(&mut k, signal, &[]);
    k.go("wait 60000");
    assert_eq!(k.byte(HDR_STATE), 1, "HDR");
    [0x56, 0x57, 0x80].into_iter().chain(0x5A..0x6C).map(|at| register(&mut k, XC_SUB_02 | at)).collect()
}

/// Stock's register read (`riu_read_u8`) of one byte.
fn register(k: &mut Keys, reg: u32) -> u8 {
    let saved = k.run.m.snapshot();
    let sr = k.run.m.cpu.sprs.get(SR);
    k.run.m.cpu.sprs.set(SR, sr & !SR_TEE);
    k.run.m.cpu.next_event = u64::MAX;
    k.run.m.cpu.r[3] = reg;
    k.run.m.call(0x24_2402, &[], &[], 10_000).unwrap();
    let value = k.run.m.cpu.r[3].to_le_bytes()[0];
    k.run.m.restore(&saved).unwrap();
    value
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn limited_range_rgb_is_expanded_in_hdr_with_the_block() {
    let monitor = skip_unless!(good("stock"));
    let bare = skip_unless!(without());
    let stock = input_matrix(waited(&bare), RGB_LIMITED);
    assert_eq!(input_matrix(waited(&bare), RGB_FULL), stock, "stock does not look at the range");
    let ours = waited(&monitor);
    assert_eq!(fix_hooked(&ours) & FIX_RANGE, FIX_RANGE);
    assert_ne!(input_matrix(ours, RGB_LIMITED), stock);
    assert_eq!(input_matrix(waited(&monitor), RGB_FULL), stock, "full range is stock's");
}
