//! Reading flash above 8 MiB, ways A, B and C, over the `SpiFlashController` port and the
//! `window_mask` switch. The Rust form of `test_way_a_reports_success_whatever_it_read` and
//! `test_what_the_probe_module_reports_in_each_case` (`test_emulator_next.py`): the probe is called directly over a
//! pattern planted at 0xA03000 (the Python test runs the built probe module through the main loop and DDC; its
//! pattern is the module's own tail, here 32 fixed bytes). Model results, not chip measurements.
//!
//! `#[ignore]`d (one boot of 68 million instructions): `cargo test --release -p emu-machine --test flash_ways -- --ignored`
#![allow(
    clippy::unreadable_literal,
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    dead_code
)]

mod common;
mod hdmi_support;

use common::{patched_image, stock_image};
use emu_machine::Machine;
use emu_machine::flash_ways::{PROBE_AT, probe, way_a, way_b, way_c};
use hdmi_support::{boot, machine};

const FULL: u32 = 0xFF_FFFF;
const WRAP: u32 = 0x7F_FFFF;

fn pattern() -> Vec<u8> {
    (0..32u8).map(|i| 0xC0 ^ i.wrapping_mul(7)).collect()
}

fn booted(image: &[u8]) -> (Machine, Vec<u8>) {
    let b = boot(image, None);
    let mut m = machine(image, false, &b.eeprom);
    m.restore(&b.snapshot).unwrap();
    (m, b.snapshot)
}

#[test]
#[ignore = "boots the firmware: cargo test --release -p emu-machine --test flash_ways -- --ignored"]
fn way_a_reports_success_whatever_it_read() {
    let Some(stock) = stock_image() else { return };
    let Some(image) = patched_image(&stock) else { return };
    let (mut m, _) = booted(&image);
    let read = way_a(&mut m, 0x33880, true, 32).unwrap();
    assert_eq!(read.result, 1);
    let mut expect = vec![0u8];
    expect.extend_from_slice(&image[0x33880..0x33880 + 31]);
    assert_eq!(read.data, expect, "the lagging register shows one byte late");
    assert_eq!(read.requests, 32);
    let direct = way_a(&mut m, 0x33880, false, 32).unwrap();
    assert_eq!((direct.result, direct.data.as_slice()), (1, &image[0x33880..0x33880 + 32]));
}

#[test]
#[ignore = "boots the firmware: cargo test --release -p emu-machine --test flash_ways -- --ignored"]
fn what_the_probe_reports_in_each_case() {
    let Some(stock) = stock_image() else { return };
    let (mut m, snapshot) = booted(&stock);
    let mut planted = stock.clone();
    planted[PROBE_AT as usize..PROBE_AT as usize + 4096].copy_from_slice(&[pattern(), vec![0; 4064]].concat());
    // (case, image, lag, window mask) -> status of way A, way C
    let cases = [
        ("pattern present", &planted, false, FULL, 1, 1),
        ("no pattern", &stock, false, FULL, 3, 3),
        ("window wraps at 8 MiB", &planted, false, WRAP, 1, 3),
        ("register data one byte late", &planted, true, FULL, 3, 1),
    ];
    for (name, image, lag, mask, a, c) in cases {
        for (way, want) in [('A', a), ('C', c)] {
            m.restore(&snapshot).unwrap();
            m.set_flash(image).unwrap();
            assert_eq!(probe(&mut m, way, lag, mask, &pattern()).unwrap(), want, "way {way}, {name}");
        }
    }
    // Way B (the size word raised) reads through the window like way C.
    for (mask, want) in [(FULL, true), (WRAP, false)] {
        m.restore(&snapshot).unwrap();
        m.set_flash(&planted).unwrap();
        m.map.control().set_window_mask(mask);
        let read = way_b(&mut m, PROBE_AT, 32).unwrap();
        assert_eq!((read.result, read.data == pattern()), (1, want), "way B, mask {mask:#x}");
        m.restore(&snapshot).unwrap();
        m.map.control().set_window_mask(FULL);
        assert_eq!(way_c(&mut m, 0x33880, 32).unwrap().data, stock[0x33880..0x33880 + 32]);
    }
}
