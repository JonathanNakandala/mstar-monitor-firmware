//! Which block the Dell application hands to the `DisplayPort` receivers, seen through the EDID SRAM write window
//! (`emu_devices::edid_sram`). Ignored tier (cold boots of the stock image, `ci` profile about 20 s each):
//! `cargo test --profile ci -p emu-machine --test edid_sram -- --ignored --nocapture`
//! Offline: nothing leaves the emulator, there is no write route to a unit, no EDID serial value is printed (classes only).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]

mod common;
mod edid_support;

use edid_support::{PAIR, Rig, SLOT_AT, boot, diff, fix_sum, image, only_patched, product, store, sum, valid};
use emu_devices::eeprom::I2cEeprom;
use emu_testkit::skip_unless;

/// What a byte run looks like, without its value.
fn class(bytes: &[u8]) -> String {
    let n = |f: fn(&u8) -> bool| bytes.iter().filter(|b| f(b)).count();
    format!(
        "{} bytes: {} digits, {} upper, {} lower, {} space/newline, {} zero",
        bytes.len(),
        n(u8::is_ascii_digit),
        n(u8::is_ascii_uppercase),
        n(u8::is_ascii_lowercase),
        n(|b| *b == b' ' || *b == b'\n'),
        n(|b| *b == 0)
    )
}

#[test]
#[ignore = "needs the flash dump; cold boot"]
fn a_blank_eeprom_serves_the_patched_smart_hdr_defaults_and_stays_blank() {
    let image = skip_unless!(image());
    let rig = boot(&image, I2cEeprom::default(), |_| {});
    let sram = rig.sram.borrow();
    assert_eq!(sram.selects(), [0x10, 0x11, 0x14, 0x15], "two blocks on each of the two receivers");
    assert_eq!((sram.strobes, sram.overwrites), (512, 0), "one pass of 4 x 128 bytes at boot");
    for (port, id, want) in [(0u8, 0x37u8, 0x4119u16), (1, 0x41, 0x411a)] {
        let (served, default) = (rig.served(port), rig.default_of(id));
        assert!(valid(&served), "port {port}");
        assert_eq!(product(&served), want);
        let d = diff(&served, &default);
        assert!(only_patched(&d), "port {port}: {d:x?}");
        assert_eq!(served[128..255], default[128..255], "block 1 is the default as it is");
        assert_eq!((served[0x10], served[0x11]), (43, 26), "week and year of the settings EEPROM (0x0D4C, 0x0D4D)");
        eprintln!(
            "port {port}: serial field {}; descriptor text {}",
            class(&served[12..16]),
            class(&served[0x4d..0x5a])
        );
    }
    // the fallback is RAM only: the stored slots are never written back (and 0x17EB holds an unrelated copy)
    let eeprom = rig.m.eeprom_data().unwrap();
    assert!(eeprom[SLOT_AT..SLOT_AT + 8 * PAIR].iter().all(|b| *b == 0xFF));
}

/// An EDID made from default `id` of `rig` with one field changed (the horizontal size) and a given week; both sums fixed.
fn stored(rig: &Rig, id: u8) -> Vec<u8> {
    let mut e = rig.default_of(id);
    e[0x15] = e[0x15].wrapping_add(3);
    e[0x10] = 12;
    fix_sum(&mut e, 0);
    fix_sum(&mut e, 1);
    assert!(valid(&e));
    e
}

#[test]
#[ignore = "needs the flash dump; two cold boots"]
fn stored_copies_are_served_and_each_invalid_one_falls_back_per_variant() {
    let image = skip_unless!(image());
    let reference = boot(&image, I2cEeprom::default(), |_| {});
    let mut eeprom = reference.m.eeprom_data().unwrap();
    let ids = [0x37u8, 0x38, 0x39, 0x3a, 0x41, 0x42, 0x43, 0x44];
    let mut want: Vec<Vec<u8>> = ids.iter().map(|id| stored(&reference, *id)).collect();
    // slot 1: block 0 sum wrong (valid block 1); slot 2: block 1 sum wrong; slot 4: block 0 sum wrong, block 1 valid;
    // slot 6: left blank; slot 7: block 1 blank (0xFF)
    want[1][0x15] ^= 0x40;
    want[2][0x95] ^= 0x40;
    want[4][0x15] ^= 0x40;
    want[7][128..].fill(0xFF);
    for (slot, edid) in want.iter().enumerate().filter(|(s, _)| *s != 6) {
        store(&mut eeprom, slot, edid);
    }
    let injected = eeprom.clone();
    let mut rig = boot(&image, I2cEeprom::with_image(&eeprom).unwrap(), |_| {});

    // Smart HDR variant (the boot state): slot 0 valid, slot 4 invalid in block 0
    assert_eq!(rig.served(0), want[0], "a valid stored copy is passed through, week and serial untouched");
    let b = rig.served(1);
    assert!(
        valid(&b) && only_patched(&diff(&b, &rig.default_of(0x41))),
        "invalid block 0: both blocks come from the default"
    );
    let strobes = rig.sram.borrow().strobes;
    let expect_default = |rig: &Rig, port: u8, id: u8, from_block: usize| {
        let (got, def) = (rig.served(port), rig.default_of(id));
        assert!(valid(&got), "id {id:#x}");
        assert!(only_patched(&diff(&got[from_block * 128..], &def[from_block * 128..])), "id {id:#x}");
        got
    };
    // (PIP/PBP byte, Smart HDR, DP version) -> variant: DP 1.2 SDR, DP 1.1 (30 Hz), PBP (wins over Smart HDR)
    rig.pick(0, false, 0x12);
    expect_default(&rig, 0, 0x38, 0); // slot 1: block 0 invalid -> default 0x38, product 4136
    assert_eq!((product(&rig.served(0)), product(&rig.served(1))), (0x4136, 0x4137));
    assert_eq!(rig.served(1), want[5], "slot 5 valid");
    rig.pick(0, false, 0x11);
    let a = expect_default(&rig, 0, 0x39, 1); // slot 2: block 0 stored, block 1 invalid -> default block 1
    assert_eq!(a[..128], want[2][..128]);
    assert_eq!((product(&a), product(&rig.served(1))), (0x411b, 0x411c));
    expect_default(&rig, 1, 0x43, 0); // slot 6 blank
    rig.pick(2, true, 0x12);
    assert_eq!(rig.served(0), want[3], "PBP: slot 3 valid, and PBP wins over Smart HDR");
    let b = rig.served(1);
    assert_eq!((product(&b), b[..128].to_vec()), (0x4126, want[7][..128].to_vec()), "slot 7: block 0 stored");
    assert!(
        valid(&b) && only_patched(&diff(&b[128..], &rig.default_of(0x44)[128..])),
        "slot 7 block 1 blank -> default"
    );
    assert_eq!(
        rig.sram.borrow().strobes,
        strobes + 3 * 512,
        "each of the three variant changes rewrites both receivers (4 x 128 bytes)"
    );
    assert_eq!(rig.m.eeprom_data().unwrap()[SLOT_AT..SLOT_AT + 8 * PAIR], injected[SLOT_AT..SLOT_AT + 8 * PAIR]);
    assert_eq!(sum(&b[..128]), 0);
}
