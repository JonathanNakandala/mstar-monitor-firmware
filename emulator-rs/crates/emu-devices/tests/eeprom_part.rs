//! The faults of the EEPROM part model, at device level: no firmware, no dump.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_devices::eeprom::{Fault, I2cEeprom, Part, Torn};

/// Clock and data as a bit-banging master drives them; returns the acknowledges of `bytes`.
fn write(chip: &mut I2cEeprom, bytes: &[u8]) -> Vec<bool> {
    chip.update(1, 1);
    chip.update(1, 0);
    chip.update(0, 0);
    let mut acks = Vec::new();
    for &byte in bytes {
        for bit in (0..8).rev() {
            let level = byte >> bit & 1;
            chip.update(0, level);
            chip.update(1, level);
            chip.update(0, level);
        }
        chip.update(0, 1);
        let ack = chip.update(1, 1) == 0;
        chip.update(0, 1);
        acks.push(ack);
        if !ack {
            break;
        }
    }
    chip.update(0, 0);
    chip.update(1, 0);
    chip.update(1, 1);
    acks
}

fn with(part: Part) -> I2cEeprom {
    let mut chip = I2cEeprom::default();
    chip.set_part(part);
    chip
}

fn faulty(fault: Fault) -> I2cEeprom {
    with(Part { fault: Some(fault), ..Part::default() })
}

#[test]
fn a_flipped_bank_bit_moves_the_write_to_the_other_half() {
    let mut chip = faulty(Fault::Flip { byte: 0, mask: 2 });
    write(&mut chip, &[0xA2, 0xFF, 0x00, 0x5A]);
    assert_eq!((chip.data()[0xFF00], chip.data()[0x1_FF00]), (0x5A, 0xFF));
}

#[test]
fn a_refused_data_byte_leaves_the_bytes_before_it_written() {
    let mut chip = faulty(Fault::Nak { byte: 4 });
    assert_eq!(write(&mut chip, &[0xA0, 0, 0, 1, 2, 3]), [true, true, true, true, false]);
    assert_eq!(chip.data()[..3], [1, 0xFF, 0xFF]);
}

#[test]
fn a_busy_part_refuses_control_bytes_and_only_its_own_address_is_taken() {
    let mut chip = with(Part { own_address_only: true, busy_naks: 2, fault: None });
    assert_eq!(write(&mut chip, &[0xA4]), [false]);
    write(&mut chip, &[0xA0, 0, 0, 7]);
    assert_eq!(write(&mut chip, &[0xA0]), [false]);
    assert_eq!(write(&mut chip, &[0xA0]), [false]);
    assert_eq!(write(&mut chip, &[0xA0]), [true]);
}

#[test]
fn a_power_cut_tears_the_written_cells_or_the_page_and_ends_the_part() {
    for (page, neighbour) in [(0, 0x11), (128, 0xFF)] {
        let mut chip = I2cEeprom::default();
        write(&mut chip, &[0xA0, 0, 0, 0x22, 0x11]);
        chip.set_part(Part { fault: Some(Fault::Cut { cycle: 0, torn: Torn::Erased, page }), ..Part::default() });
        write(&mut chip, &[0xA0, 0, 0, 0x33]);
        assert!(chip.lost_power());
        assert_eq!(chip.data()[..2], [0xFF, neighbour]);
        assert_eq!(write(&mut chip, &[0xA0]), [false]);
    }
}

#[test]
fn old_leaves_the_cells_as_they_were() {
    let mut chip = faulty(Fault::Cut { cycle: 1, torn: Torn::Old, page: 0 });
    write(&mut chip, &[0xA0, 0, 0, 1]);
    write(&mut chip, &[0xA0, 0, 0, 2]);
    assert_eq!((chip.data()[0], chip.traffic().cycles), (1, 2));
}
