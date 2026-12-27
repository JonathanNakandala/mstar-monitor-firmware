//! Isolated cases of the two named translation regressions of the reference emulator: a halfword load whose destination is its own base register, and `bn.xori` with a sign-extended
//! byte. Each is the real machine code of the Python test run through the decoder and `Cpu::step`: no boot, no dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::unreadable_literal, clippy::cast_possible_truncation)]

use emu_aeon_exec::{Cpu, CpuMemory};
use emu_bus::MemoryMap;
use emu_core::{Addr, Width};

fn machine(code: &[u8], at: u32) -> (Cpu, MemoryMap) {
    let mut map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    for (i, b) in code.iter().enumerate() {
        map.store(Addr::new(at + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    let mut cpu = Cpu::new();
    cpu.pc = at;
    (cpu, map)
}

/// `bg.lhz r7,-0x448a(r7)` (bytes e8 e7 bb 77) with r7 = 0x470000: the address is formed from the old r7 before the
/// load overwrites it.
#[test]
fn a_halfword_load_into_its_own_base_register_forms_the_address_from_the_old_value() {
    let (mut cpu, mut map) = machine(&[0xe8, 0xe7, 0xbb, 0x77], 0x1000);
    let address = 0x47_0000 - 0x448A;
    map.store(Addr::new(address), Width::Half, 0x1234).unwrap();
    cpu.r[7] = 0x47_0000;
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.r[7], 0x1234);
    assert_eq!(cpu.pc, 0x1004);
}

/// The same load with the halfword's high bit set: it is zero-extended (`lhz`), so the base register ends as 0x00008001.
#[test]
fn the_halfword_load_into_its_own_base_register_zero_extends() {
    let (mut cpu, mut map) = machine(&[0xe8, 0xe7, 0xbb, 0x77], 0x1000);
    map.store(Addr::new(0x47_0000 - 0x448A), Width::Half, 0x8001).unwrap();
    cpu.r[7] = 0x47_0000;
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.r[7], 0x8001);
}

/// `bn.xori r3,r5,-1` (bytes 58 65 ff): the immediate is the sign-extended byte 0xff, so r3 = ~r5 (the Python module
/// used to give the instruction no semantics).
#[test]
fn exclusive_or_with_a_sign_extended_byte_inverts_the_source() {
    let (mut cpu, mut map) = machine(&[0x58, 0x65, 0xff], 0x1000);
    (cpu.r[3], cpu.r[5]) = (7, 0x0F0F_1234);
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.r[3], 0xF0F0_EDCB);
    assert_eq!(cpu.r[5], 0x0F0F_1234, "the source is unchanged");
    assert_eq!(cpu.pc, 0x1003);
}

/// A positive immediate is not extended: `bn.xori r3,r5,0x7f` (bytes 58 65 7f) flips only the low seven bits.
#[test]
fn exclusive_or_with_a_positive_byte_is_not_sign_extended() {
    let (mut cpu, mut map) = machine(&[0x58, 0x65, 0x7f], 0x1000);
    (cpu.r[3], cpu.r[5]) = (7, 0x0F0F_1234);
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.r[3], 0x0F0F_1234 ^ 0x7F);
}
