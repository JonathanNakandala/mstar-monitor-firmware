//! ESR and EEAR numbering, the SR mirror of F and CY, and the bus-error EEAR, as the vendor simulator does them.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::unreadable_literal)]

use emu_aeon_exec::{Cpu, CpuMemory, flags};
use emu_bus::MemoryMap;
use emu_core::{Addr, Spr, Width};

const SR: u16 = 0x11;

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

fn hex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

#[test]
fn eear_is_spr_0x30_and_esr_is_spr_0x40() {
    assert_eq!((Spr::EEAR.0, Spr::ESR.0), (0x30, 0x40));
    // bg.movhi r7,0x46; bg.ori r7,r7,1; bn.sw 0(r7),r0 raises the alignment exception
    let (mut cpu, mut map) = machine(&hex("c0e008c1c8e700010c07008529"), 0x30_0000);
    cpu.traps.alignment = true;
    cpu.sprs.set(SR, 0x8007);
    cpu.step_block(&mut map).unwrap();
    assert_eq!(cpu.spr(Spr(0x30)), Ok(0x46_0001), "SPR 0x30 is EEAR");
    assert_eq!(cpu.spr(Spr(0x40)), Ok(0x8007), "SPR 0x40 is ESR");
}

#[test]
fn rfe_restores_sr_from_spr_0x40_not_0x30() {
    // bt.rfe
    let (mut cpu, mut map) = machine(&hex("8400"), 0x30_0000);
    cpu.set_spr(Spr::EPCR, 0x40_1234).unwrap();
    cpu.set_spr(Spr(0x40), 0x8007).unwrap();
    cpu.set_spr(Spr(0x30), 0x1111).unwrap();
    cpu.step_block(&mut map).unwrap();
    assert_eq!((cpu.pc, cpu.spr(Spr::SR)), (0x40_1234, Ok(0x8007)));
}

#[test]
fn sr_bits_9_and_10_read_f_and_cy() {
    let mut cpu = Cpu::new();
    assert_eq!(cpu.spr(Spr::SR), Ok(1));
    cpu.f[flags::F] = 1;
    assert_eq!(cpu.spr(Spr::SR), Ok(0x201));
    cpu.f[flags::CY] = 1;
    assert_eq!(cpu.spr(Spr::SR), Ok(0x601));
    cpu.f[flags::F] = 0;
    assert_eq!(cpu.spr(Spr::SR), Ok(0x401));
}

#[test]
fn writing_sr_sets_f_and_cy_and_ov_is_not_mirrored() {
    let mut cpu = Cpu::new();
    cpu.f[flags::OV] = 1;
    cpu.set_spr(Spr::SR, 0x8601).unwrap();
    assert_eq!((cpu.f[flags::F], cpu.f[flags::CY], cpu.f[flags::OV]), (1, 1, 1));
    assert_eq!(cpu.spr(Spr::SR), Ok(0x8601));
    cpu.set_spr(Spr::SR, 0x8001).unwrap();
    assert_eq!((cpu.f[flags::F], cpu.f[flags::CY], cpu.spr(Spr::SR)), (0, 0, Ok(0x8001)));
    // all ones reads back as all ones
    cpu.set_spr(Spr::SR, u32::MAX).unwrap();
    assert_eq!(cpu.spr(Spr::SR), Ok(u32::MAX));
}

#[test]
fn f_after_a_compare_shows_in_sr() {
    // bn.sfeq r4,r5 (the first instruction of the S4 scenario sr_f_after_sfeq)
    let (mut cpu, mut map) = machine(&hex("5c8505"), 0x30_0000);
    cpu.r[4] = 3;
    cpu.r[5] = 3;
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.f[flags::F], 1);
    assert_eq!(cpu.spr(Spr::SR).unwrap() & 0x600, 0x200);
}

#[test]
fn the_exception_entry_saves_the_mirrored_sr_and_rfe_restores_the_flags() {
    let (mut cpu, mut map) = machine(&hex("c0e008c1c8e700010c07008529"), 0x30_0000);
    cpu.traps.alignment = true;
    cpu.sprs.set(SR, 0x8007);
    cpu.f[flags::F] = 1;
    cpu.f[flags::CY] = 1;
    cpu.step_block(&mut map).unwrap();
    assert_eq!(cpu.spr(Spr::ESR), Ok(0x8607), "ESR carries F and CY in bits 9 and 10");
    cpu.f[flags::F] = 0;
    cpu.f[flags::CY] = 0;
    cpu.pc = 0x20_0600;
    cpu.sprs.set(0x20, 0x30_0100);
    map.store(Addr::new(0x20_0600), Width::Byte, 0x84).unwrap();
    map.store(Addr::new(0x20_0601), Width::Byte, 0x00).unwrap();
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.f[flags::F], cpu.f[flags::CY], cpu.spr(Spr::SR)), (1, 1, Ok(0x8607)));
}

#[test]
fn a_bus_error_saves_the_faulting_address_in_spr_0x30() {
    // r7 = 0x5424ec; sw 0(r7),r0 stores to flash while xip is on: a bus error at that address
    let at = 0x200_0000;
    let (mut cpu, mut map) = machine(&hex("c0e00a81c8e724ec0c0700c0e00c018529"), at);
    map.control().set_xip(true);
    cpu.traps.bus_error = true;
    cpu.sprs.set(0x30, 0x1234);
    cpu.step_block(&mut map).unwrap();
    assert_eq!((cpu.spr(Spr::EEAR), cpu.pc), (Ok(0x54_24ec), 0x20_0200));
}

#[test]
fn the_mirror_is_on_by_default_and_off_gives_the_oracle_latch() {
    assert!(Cpu::new().quirks.sr_flag_mirror, "on by default");
    let mut cpu = Cpu::new();
    cpu.quirks.sr_flag_mirror = false;
    cpu.f[flags::F] = 1;
    cpu.f[flags::CY] = 1;
    assert_eq!(cpu.spr(Spr::SR), Ok(1), "F and CY do not show in SR");
    cpu.set_spr(Spr::SR, 0x8001).unwrap();
    assert_eq!((cpu.f[flags::F], cpu.f[flags::CY], cpu.spr(Spr::SR)), (1, 1, Ok(0x8001)));
    cpu.set_spr(Spr::SR, u32::MAX).unwrap();
    assert_eq!(cpu.spr(Spr::SR), Ok(u32::MAX));
}

#[test]
fn with_the_mirror_off_esr_saves_the_plain_latch_and_rfe_leaves_the_flags() {
    let (mut cpu, mut map) = machine(&hex("c0e008c1c8e700010c07008529"), 0x30_0000);
    cpu.quirks.sr_flag_mirror = false;
    cpu.traps.alignment = true;
    cpu.sprs.set(SR, 0x8007);
    cpu.f[flags::F] = 1;
    cpu.f[flags::CY] = 1;
    cpu.step_block(&mut map).unwrap();
    assert_eq!(cpu.spr(Spr::ESR), Ok(0x8007), "no F and CY in ESR");
    cpu.f[flags::F] = 0;
    cpu.pc = 0x20_0600;
    cpu.sprs.set(0x20, 0x30_0100);
    map.store(Addr::new(0x20_0600), Width::Byte, 0x84).unwrap();
    map.store(Addr::new(0x20_0601), Width::Byte, 0x00).unwrap();
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.f[flags::F], cpu.f[flags::CY], cpu.spr(Spr::SR)), (0, 1, Ok(0x8007)));
}
