//! A board's own start bit (`SelfClearStart::with`): set by a write, read back as 0, also inside an XC sub-bank.
#![allow(clippy::unwrap_used, clippy::panic)]

use emu_bus::rules::SelfClearStart;
use emu_bus::{RegisterFile, StrictTable};

const BIT: u32 = 0xA020_5FF9;

fn file() -> RegisterFile {
    RegisterFile::new(StrictTable::load("{}").unwrap(), true, vec![Box::new(SelfClearStart::with(&[BIT], 0x80))])
}

#[test]
fn the_start_bit_reads_clear_and_the_other_bits_stay() {
    let mut f = file();
    f.write_at(BIT, 1, 0x93).unwrap();
    assert_eq!(f.read_at(BIT, 1).unwrap(), 0x13);
    assert_eq!(f.read_at(BIT - 1, 1).unwrap(), 0, "the neighbour byte is not claimed");
}

#[test]
fn the_start_bit_reads_clear_in_a_sub_bank() {
    let mut f = file();
    f.write_at(0xA020_5E00, 1, 0x1C).unwrap();
    f.write_at(BIT, 1, 0x93).unwrap();
    assert_eq!(f.read_at(BIT, 1).unwrap(), 0x13);
}
