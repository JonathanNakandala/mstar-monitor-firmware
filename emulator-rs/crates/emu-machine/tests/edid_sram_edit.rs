//! An edited built-in default is the block served when the stored copy is invalid, and is not served when a valid
//! stored copy exists. The edit is one byte of the default in the booted machine's memory (a synthetic test edit at the
//! entry of the slot validator); no image, file or repository content is modified. Ignored tier (four cold boots):
//! `cargo test --profile ci -p emu-machine --test edid_sram_edit -- --ignored`
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
mod edid_support;

use edid_support::{DEFAULTS, IDS, Rig, SLOT_AT, boot, diff, fix_sum, image, store, sum, valid};
use emu_devices::eeprom::I2cEeprom;
use emu_machine::Machine;
use emu_testkit::skip_unless;

/// The horizontal size byte, a field the firmware never patches [C].
const FIELD: usize = 0x15;

/// Adds 1 to `FIELD` of the defaults 0x37 (DP A) and 0x41 (DP B) in memory; their stored checksums are then wrong.
fn edit_defaults(m: &mut Machine) {
    for id in [0x37u8, 0x41] {
        let at = DEFAULTS + 0x100 * IDS.iter().position(|x| *x == id).unwrap() as u32 + FIELD as u32;
        let old = m.read_memory(at, 1).unwrap()[0];
        m.write_memory(at, &[old + 1]).unwrap();
    }
}

#[test]
#[ignore = "needs the flash dump; four cold boots"]
fn an_edited_default_is_served_only_when_the_stored_copy_is_invalid() {
    let image = skip_unless!(image());
    let blank = || I2cEeprom::default();
    let reference = boot(&image, blank(), |_| {});
    let orig = [reference.served(0), reference.served(1)];

    // (a) nothing stored: the edit is what the receivers get, as the only change, with recomputed sums
    let a = boot(&image, blank(), edit_defaults);
    for port in 0..2u8 {
        let (got, was) = (a.served(port), &orig[usize::from(port)]);
        assert_eq!(diff(&got, was), [FIELD, 0x7f], "port {port}: the edited field and block 0's recomputed sum");
        assert_eq!(got[FIELD], was[FIELD] + 1);
        assert!(valid(&got));
    }
    assert_ne!(
        sum(&a.m.read_memory(DEFAULTS + 0x100 * 8, 128).unwrap()),
        0,
        "the default's own sum is stale after the edit"
    );

    // (b) valid stored copies (a patched default with another week): the same edit is not served
    let mut eeprom = reference.m.eeprom_data().unwrap();
    let valid_copy = |port: usize| {
        let mut e = orig[port].clone();
        e[0x10] = 12;
        fix_sum(&mut e, 0);
        e
    };
    store(&mut eeprom, 0, &valid_copy(0));
    store(&mut eeprom, 4, &valid_copy(1));
    let b = boot(&image, I2cEeprom::with_image(&eeprom).unwrap(), edit_defaults);
    for port in 0..2u8 {
        let got = b.served(port);
        assert_eq!(got, valid_copy(usize::from(port)), "port {port}: the stored copy, byte for byte");
        assert_eq!(got[FIELD], orig[usize::from(port)][FIELD], "the edited default is not served");
    }

    // (c) the stored copy of DP A has a wrong sum, the one of DP B is still valid: A gets the edited default, B its copy
    let mut bad = valid_copy(0);
    bad[0x40] ^= 1;
    store(&mut eeprom, 0, &bad);
    let c: Rig = boot(&image, I2cEeprom::with_image(&eeprom).unwrap(), edit_defaults);
    assert_eq!(diff(&c.served(0), &orig[0]), [FIELD, 0x7f]);
    assert_eq!(c.served(1), valid_copy(1));
    assert_eq!(c.m.eeprom_data().unwrap()[SLOT_AT..SLOT_AT + 0x100][0x40], bad[0x40], "the bad copy is left in place");
}
