//! A byte an event holds (declared) is readable even when the strict table has no row for it (an event's level
//! bytes, such as the Dell cable-detect byte `0xa000094c`); when the event lets go the table decides again.
#![allow(clippy::unwrap_used, clippy::panic)]

use emu_bus::{RegisterFile, StrictTable};
use emu_core::EmuError;
use std::collections::{BTreeMap, BTreeSet};

const BYTE: u32 = 0xA000_094C;

#[test]
fn an_overlaid_byte_is_not_a_stray_access_and_the_table_decides_again_afterwards() {
    let mut f = RegisterFile::new(StrictTable::load("{}").unwrap(), false, Vec::new());
    assert!(matches!(f.read_at(BYTE, 1), Err(EmuError::UnknownRegister(_))), "strict: no row, no read");
    f.set_signal(BTreeMap::from([(BYTE, 0x01)]));
    assert!(matches!(f.read_at(BYTE, 1), Err(EmuError::UnknownRegister(_))), "a signal row alone follows the table");
    f.set_declared(BTreeSet::from([BYTE]));
    assert_eq!(f.read_at(BYTE, 1).unwrap(), 0x01);
    assert_eq!(f.read_at(BYTE, 1).unwrap(), 0x01, "and again (no fast-path mark)");
    f.set_signal(BTreeMap::new());
    f.set_declared(BTreeSet::new());
    assert!(matches!(f.read_at(BYTE, 1), Err(EmuError::UnknownRegister(_))));
    assert!(matches!(f.read_at(BYTE + 1, 1), Err(EmuError::UnknownRegister(_))), "a neighbour was never overlaid");
}
