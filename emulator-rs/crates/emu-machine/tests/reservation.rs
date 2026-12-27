//! The module reservation guard. The Rust form of the two `test_emulator_next` reservation tests
//! (`test_a_store_past_the_reservation_is_caught_before_it_happens`, `test_a_payload_that_does_not_fit_is_refused`), on a
//! machine with an empty flash (the modules are four instructions) and, `#[ignore]`d, on the booted firmware.
#![allow(
    clippy::single_range_in_vec_init,
    clippy::unreadable_literal,
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    dead_code
)]

mod common;
mod hdmi_support;

use common::stock_image;
use emu_machine::reservation::{Guard, LOAD, NEW_BREAK, Outcome, Overrun, STATE, check_fits};
use emu_machine::{Machine, registers_path};
use hdmi_support::{boot, machine, word};

/// bg.movhi r7,hi; bg.ori r7,r7,lo; bn.sw 0(r7),r0; bt.jr r9 (assembled with the vendor toolchain).
const STORES: [(&str, &str, u32); 3] = [
    ("last word inside", "c0e00a81c8e724ec0c07008529", 0x5424EC),
    ("first word past", "c0e00a81c8e724f00c07008529", 0x5424F0),
    ("far away", "c0e00c01c8e700000c07008529", 0x0060_0000),
];

fn bytes(hex: &str) -> Vec<u8> {
    (0..hex.len()).step_by(2).map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap()).collect()
}

fn run_cases(m: &mut Machine) {
    for (name, hex, target) in STORES {
        m.write_memory(target & !3, &[0xA5; 4]).unwrap();
        m.write_memory(LOAD, &bytes(hex)).unwrap();
        let outcome = Guard::call_module(m, false, &[], &[], 10_000).unwrap();
        let after = word(m, target & !3);
        if name == "last word inside" {
            assert_eq!(outcome, Outcome::Stopped(Machine::CALL_RETURN), "{name}");
            assert_eq!(after, 0, "{name}: the store happened");
        } else {
            assert_eq!(outcome, Outcome::Overrun(Overrun { address: target, size: 4, pc: LOAD }), "{name}");
            assert_eq!(after, 0xA5A5_A5A5, "{name}: refused before it happened");
        }
        assert!(m.watches().is_empty(), "disarmed");
    }
}

#[test]
fn a_store_past_the_reservation_is_caught_before_it_happens() {
    if registers_path().is_none() {
        return;
    }
    let mut m = Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap();
    m.map.control().set_xip(false);
    m.cpu.r[1] = 0x0100_0000;
    run_cases(&mut m);
}

/// The module of `STORES` with another target: `movhi` carries `(addr >> 16) << 5 | 1`, `ori` the low half.
fn store_to(addr: u32) -> Vec<u8> {
    let mut v = bytes("c0e00a81c8e724ec0c07008529");
    v[0..4].copy_from_slice(&(0xc0e0_0000u32 | ((addr >> 16) << 5 | 1)).to_be_bytes());
    v[4..8].copy_from_slice(&(0xc8e7_0000u32 | (addr & 0xFFFF)).to_be_bytes());
    v
}

#[test]
fn the_stack_an_extra_range_and_strict_mode_decide_what_is_allowed() {
    if registers_path().is_none() {
        return;
    }
    let mut m = Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap();
    m.map.control().set_xip(false);
    m.cpu.r[1] = 0x0070_0000;
    let returned = Outcome::Stopped(Machine::CALL_RETURN);
    let call = |m: &mut Machine, addr: u32, strict: bool, extra: &[std::ops::Range<u32>]| {
        m.write_memory(LOAD, &store_to(addr)).unwrap();
        Guard::call_module(m, strict, extra, &[], 10_000).unwrap()
    };
    assert_eq!(call(&mut m, 0x006F_FFF8, false, &[]), returned, "below the stack pointer");
    assert_eq!(call(&mut m, 0x006F_F000, false, &[]), returned, "the far end of the stack room");
    assert!(matches!(call(&mut m, 0x006E_FFF8, false, &[]), Outcome::Overrun(_)), "below the room");
    assert!(matches!(call(&mut m, 0x0070_0008, false, &[]), Outcome::Overrun(_)), "above the pointer");
    assert_eq!(call(&mut m, 0x0090_0000, false, &[0x90_0000..0x90_0010]), returned, "an extra range");
    assert_eq!(
        call(&mut m, 0x0090_0010, false, &[0x90_0000..0x90_0010]),
        Outcome::Overrun(Overrun { address: 0x90_0010, size: 4, pc: LOAD })
    );
    assert_eq!(m.watches().len(), 0);
}

#[test]
fn a_payload_that_does_not_fit_is_refused() {
    assert_eq!(check_fits(0x534000, 0x5424F0 - 0x534000), Ok(()));
    for (load, length) in [(0x534000, 0xE4F1), (0x5324F0, 16), (0x542500, 16), (0x534000, 0)] {
        assert!(check_fits(load, length).is_err(), "{load:#x} {length:#x}");
    }
    assert_eq!((STATE, NEW_BREAK), (0x5324F0, 0x5424F0));
}

/// The three stores on the booted stock firmware (one boot of 68 million instructions).
#[test]
#[ignore = "boots the firmware: cargo test --release -p emu-machine --test reservation -- --ignored"]
fn the_guard_on_the_booted_firmware() {
    let Some(image) = stock_image() else { return };
    let b = boot(&image, None);
    let mut m = machine(&image, false, &b.eeprom);
    m.restore(&b.snapshot).unwrap();
    run_cases(&mut m);
}
