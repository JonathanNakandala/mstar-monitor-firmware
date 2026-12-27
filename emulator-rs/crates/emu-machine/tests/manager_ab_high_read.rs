//! What the manager does if the processor cannot read its two copies above 8 MiB: the window wraps at 8 MiB, or
//! returns bytes that are not the flash's. The one monitor that was tried reads them. Needs the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_support;

use emu_testkit::skip_unless;
use safe_loader_support::manager::*;
use safe_loader_support::*;

/// Window decode of 23 bits: `0xa10000` reads `0x210000`.
const WRAP: u32 = 0x7F_FFFF;
const FULL: u32 = 0xFF_FFFF;

/// Three power-ons with good flash and `mask`: the monitor runs with no code, the manager stays healthy (so the loader
/// keeps it) and nothing is recorded against a copy.
fn stock_behaviour(mut mon: Monitor, mask: u32, errors: [u8; 2], what: &str) {
    for n in 0..3 {
        let mut run = mon.power_on();
        run.m.map.control().set_window_mask(mask);
        assert_eq!(live_on(&mut run), Saw::NoCode, "{what}, power-on {n}");
        assert_eq!((run.manager_phase(), run.errors(), run.calls() > 0), (FAILED, errors, true), "{what}");
        mon.power_off(&run);
        assert_eq!(mon.record()[4], 3, "{what}: the loader got its three attempts back");
    }
    assert_eq!(mon.ban(), [0xFF; 8], "{what}");
}

/// Bytes with no structure, the same every run.
fn noise(mut seed: u32) -> Vec<u8> {
    (0..SLOT_SIZE)
        .map(|_| {
            seed = seed.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
            (seed >> 24) as u8
        })
        .collect()
}

#[test]
#[ignore = "full boots; needs the dump"]
fn a_window_that_wraps_at_8_mib_leaves_stock_behaviour() {
    let stock = skip_unless!(stock());
    stock_behaviour(with_codes(&stock, "healthy", "healthy"), WRAP, [1, 1], "wraps");
}

#[test]
#[ignore = "full boots; needs the dump"]
fn wrong_bytes_above_8_mib_leave_stock_behaviour() {
    let stock = skip_unless!(stock());
    let body = code("healthy");
    let (a, b) = (pack(&body, COPY_A, 2), pack(&body, COPY_B, 1));
    for (what, bytes, errors) in
        [("all ones", [vec![0xFF; 64], vec![0xFF; 64]], [1, 1]), ("noise", [noise(1), noise(2)], [1, 1])]
    {
        stock_behaviour(monitor(image(&stock, "safe_loader", &bytes[0], &bytes[1])), FULL, errors, what);
    }
    // The header reads right and the body does not: the CRC (error 9) refuses both.
    let spoil = |mut packed: Vec<u8>| {
        packed[32..].iter_mut().for_each(|byte| *byte ^= 0x80);
        packed
    };
    stock_behaviour(monitor(image(&stock, "safe_loader", &spoil(a), &spoil(b))), FULL, [9, 9], "body wrong");
}
