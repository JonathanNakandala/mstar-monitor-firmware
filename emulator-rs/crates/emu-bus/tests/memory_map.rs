//! `MemoryMap` behaviours that do not need the Python trace.
#![allow(clippy::unwrap_used, clippy::panic)]

use emu_bus::MemoryMap;
use emu_core::{Addr, EmuError, Width};

fn map() -> MemoryMap {
    let flash: Vec<u8> = (0..0x0100_0000u32).map(|i| (i >> 4) as u8).collect();
    MemoryMap::new(flash).unwrap()
}

#[test]
fn image_must_be_16_mib() {
    assert!(matches!(MemoryMap::new(vec![0; 10]), Err(EmuError::InvalidImage(_))));
}

#[test]
fn xip_then_remap() {
    let mut m = map();
    assert_eq!(m.read(Addr::new(0x100), Width::Byte), Ok(0x10));
    assert_eq!(m.write(Addr::new(0x100), Width::Byte, 1), Err(EmuError::ReadOnlyStore(Addr::new(0x100))));
    assert_eq!(m.read(Addr::new(0x0100_0000), Width::Byte), Ok(0x5a));
    m.control().set_xip(false);
    assert_eq!(m.read(Addr::new(0x100), Width::Byte), Ok(0x5a));
    m.write(Addr::new(0x100), Width::Word, 0xdead_beef).unwrap();
    assert_eq!(m.read(Addr::new(0x8000_0100), Width::Word), Ok(0xdead_beef));
    // After the remap a word may straddle the old flash edge.
    m.write(Addr::new(0x00ff_fffe), Width::Word, 0x1122_3344).unwrap();
    assert_eq!(m.read(Addr::new(0x0100_0000), Width::Half), Ok(0x1122));
}

#[test]
fn window_and_mask() {
    let mut m = map();
    assert!(matches!(m.read(Addr::new(0xc000_0000), Width::Byte), Err(EmuError::BadAccess { .. })));
    m.control().set_window_on(true);
    assert_eq!(m.read(Addr::new(0xc000_1000), Width::Byte), Ok(0x00));
    assert_eq!(m.read(Addr::new(0xc000_0100), Width::Byte), Ok(0x10));
    m.control().set_window_mask(0xff);
    assert_eq!(m.read(Addr::new(0xc000_0110), Width::Byte), Ok(0x01));
    assert!(m.write(Addr::new(0xc000_0000), Width::Byte, 0).is_err());
}

#[test]
fn sram_fill_and_wild_reads() {
    let mut m = map();
    assert_eq!(m.read(Addr::new(0xb000_0000), Width::Word), Ok(0x5a5a_5a5a));
    assert!(m.read(Addr::new(0xb001_0000), Width::Byte).is_err());
    m.allow_wild(Addr::new(0xb001_0000), "test");
    assert_eq!(m.read(Addr::new(0xb001_0000), Width::Half), Ok(0x5a5a));
    assert_eq!(m.wild_reads().get(&0xb001_0000), Some(&1));
    assert!(m.read(Addr::new(0xa000_0000), Width::Byte).is_err()); // nothing mapped there yet
    assert!(m.write(Addr::new(0xb001_0000), Width::Byte, 1).is_err()); // stores are never wild
}
