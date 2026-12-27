//! The Dell's first-boot HDMI EDID programmer against the modelled external EEPROMs. The gate (both cable-detect
//! pads read 1) is opened by the documented harness override [A]; everything else is the firmware's own bit-bang I2C.
//! Edits are one byte in the booted machine's memory, never an image, a file or the repository. Ignored tier (cold boots,
//! about 15 s each): `cargo test --profile ci -p emu-machine --test hdmi_eeprom -- --ignored`
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
mod hdmi_eeprom_support;

use emu_devices::eeprom::I2cEeprom;
use emu_machine::Machine;
use emu_testkit::skip_unless;
use hdmi_eeprom_support::{FLAG_AT, PROGRAMMED, Run, SLOTS, boot, diff, image, only_patched, sum};

/// Products of the six programmed defaults (Smart HDR, SDR, PBP of HDMI 1, then of HDMI 2) [C].
const PRODUCTS: [u16; 6] = [0x4116, 0x4115, 0x411D, 0x4118, 0x4117, 0x411E];
/// The horizontal size byte, a field the firmware never patches [C].
const FIELD: usize = 0x15;

fn first_boot(image: &[u8]) -> Run {
    boot(image, I2cEeprom::default(), true, |_| {})
}

#[test]
#[ignore = "needs the flash dump; cold boot"]
fn the_first_boot_programs_the_defaults_into_all_six_banks() {
    let image = skip_unless!(image());
    let r = first_boot(&image);
    assert!(r.programmed, "the gate is open and the flag is clear: the programmer runs");
    for (i, (port, bank, id)) in SLOTS.into_iter().enumerate() {
        let (stored, default) = (r.stored(port, bank), r.m.edid_default(id).unwrap());
        assert_eq!(stored.len(), 256);
        let d = diff(&stored, &default);
        assert!(only_patched(&d), "id {id:#x}: only run-time patched fields differ, got {d:x?}");
        assert!(sum(&stored[..128]) == 0 && sum(&stored[128..]) == 0, "id {id:#x}: both block sums are 0");
        assert_eq!(stored[..8], [0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0]);
        assert_eq!(u16::from_le_bytes([stored[10], stored[11]]), PRODUCTS[i], "id {id:#x}");
    }
    assert_eq!(r.settings()[FLAG_AT], PROGRAMMED, "the flag is stored in the settings EEPROM");
    // 6 slots x 256 bytes in 8-byte pages, each page its own stop; the write cycle refused the address byte that
    // followed each stop, which the firmware's 10-try address loop rode out
    assert_eq!(r.page_writes(), 6 * 32);
    assert_eq!(r.pads.borrow().window_opens, 12, "the enable window opens once per 128-byte block");
    for (port, bank, _) in SLOTS {
        let part = r.pads.borrow().part(port, bank);
        let part = part.borrow();
        assert!(part.writes.iter().all(|(at, bytes)| bytes.len() == 8 && at % 8 == 0), "{port}/{bank}");
        assert!(part.refused >= 31, "{port}/{bank}: {} refused address bytes", part.refused);
    }
}

#[test]
#[ignore = "needs the flash dump; cold boot"]
fn the_gate_is_closed_without_the_override() {
    let image = skip_unless!(image());
    let r = boot(&image, I2cEeprom::default(), false, |_| {});
    assert!(!r.programmed);
    assert_eq!(r.page_writes(), 0);
    assert_eq!(r.settings()[FLAG_AT], 0xFF, "nothing was recorded");
}

#[test]
#[ignore = "needs the flash dump; three cold boots"]
fn the_flag_prevents_a_second_run_and_clearing_it_programs_again() {
    let image = skip_unless!(image());
    let first = first_boot(&image);
    let mut settings = first.settings();
    let reference: Vec<Vec<u8>> = SLOTS.iter().map(|(p, b, _)| first.stored(*p, *b)).collect();

    // flag set, fresh blank parts: the programmer does not run
    let second = boot(&image, I2cEeprom::with_image(&settings).unwrap(), true, |_| {});
    assert!(!second.programmed);
    assert_eq!(second.page_writes(), 0);
    assert!(SLOTS.iter().all(|(p, b, _)| second.stored(*p, *b).iter().all(|x| *x == 0xFF)), "the parts stay blank");

    // flag cleared (the factory command and the settings default path do this, 0x27b94f): it programs again
    settings[FLAG_AT] = 0xFF;
    let third = boot(&image, I2cEeprom::with_image(&settings).unwrap(), true, |_| {});
    assert!(third.programmed);
    assert_eq!(third.settings()[FLAG_AT], PROGRAMMED);
    for (i, (p, b, _)) in SLOTS.iter().enumerate() {
        assert_eq!(&third.stored(*p, *b), &reference[i], "the same bytes as the first run, slot {i}");
    }
}

/// Adds 1 to `FIELD` of the defaults 0x0d (HDMI 1 HDR) and 0x1a (HDMI 2 PBP) in memory at the programmer's entry.
fn edit_defaults(m: &mut Machine) {
    for id in [0x0du8, 0x1a] {
        let at = emu_machine::EDID_DEFAULTS
            + 0x100 * u32::from(emu_machine::EDID_DEFAULT_IDS.iter().position(|x| *x == id).unwrap() as u8)
            + FIELD as u32;
        let old = m.read_memory(at, 1).unwrap()[0];
        m.write_memory(at, &[old + 1]).unwrap();
    }
}

#[test]
#[ignore = "needs the flash dump; two cold boots"]
fn an_edited_default_is_what_gets_programmed() {
    let image = skip_unless!(image());
    let before = image.clone();
    let reference = first_boot(&image);
    let edited = boot(&image, I2cEeprom::default(), true, edit_defaults);
    assert_eq!(image, before, "the edit lives in the booted machine only");
    for (i, (port, bank, id)) in SLOTS.into_iter().enumerate() {
        let (got, was) = (edited.stored(port, bank), reference.stored(port, bank));
        if matches!(id, 0x0d | 0x1a) {
            assert_eq!(diff(&got, &was), [FIELD, 0x7f], "slot {i}: the edited field and block 0's recomputed sum");
            assert_eq!(got[FIELD], was[FIELD] + 1);
            assert_eq!(sum(&got[..128]), 0, "the firmware repairs the block sum");
        } else {
            assert_eq!(got, was, "slot {i} is untouched");
        }
    }
}

#[test]
#[ignore = "needs the flash dump; two cold boots"]
fn the_firmware_rides_out_nine_refused_addresses_but_not_ten() {
    let image = skip_unless!(image());
    let run = |polls: u8| {
        let mut m = Machine::from_flash(&image).unwrap();
        m.attach_eeprom(I2cEeprom::default());
        let pads = m.attach_hdmi_edid();
        pads.borrow_mut().set_no_cable(true);
        for (p, b, _) in SLOTS {
            pads.borrow().part(p, b).borrow_mut().set_cycle_polls(polls);
        }
        m.run_until(&[emu_machine::MAIN_LOOP], emu_machine::BOOT_LIMIT).unwrap();
        let lost = SLOTS
            .iter()
            .filter(|(p, b, id)| {
                diff(&pads.borrow().part(*p, *b).borrow().data()[..], &m.edid_default(*id).unwrap())
                    .iter()
                    .any(|o| !(0x0c..=0x11).contains(o) && !(0x4d..=0x59).contains(o) && *o != 0x7f && *o != 0xff)
            })
            .count();
        (lost, m.eeprom_data().unwrap()[FLAG_AT])
    };
    assert_eq!(run(9), (0, PROGRAMMED), "the tenth address try is answered");
    let (lost, flag) = run(10);
    assert!(lost > 0, "ten refusals exhaust the ten tries and pages are lost");
    println!("polls 10: {lost} of 6 slots damaged, flag {flag:#x}");
}
