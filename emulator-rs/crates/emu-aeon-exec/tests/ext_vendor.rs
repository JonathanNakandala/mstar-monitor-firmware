//! The vendor extension instructions behind `Quirks::ext_insn`. Off (the default) they stay unmodelled, exactly as
//! the reference emulator has them; on, they run. The recorded vendor simulator cases are not in this repository.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::unreadable_literal, clippy::cast_possible_truncation)]

use emu_aeon_exec::spr::MUL_HIGH;
use emu_aeon_exec::{Cpu, CpuMemory, Quirks};
use emu_bus::MemoryMap;
use emu_core::{Addr, EmuError, Width};

fn machine(code: &[u8], on: bool) -> (Cpu, MemoryMap) {
    let mut map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    for (i, b) in code.iter().enumerate() {
        map.store(Addr::new(0xB000_0000 + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    let mut cpu = Cpu::new();
    cpu.quirks = Quirks { ext_insn: on, ..Quirks::default() };
    cpu.pc = 0xB000_0000;
    (cpu, map)
}

const FL1: [u8; 3] = [0x5c, 0xe3, 0x0c]; // b.fl1 r7,r3 from the vendor case
const DIVL: [u8; 4] = [0xa0, 0xc3, 0x20, 0x40]; // bg.divl r6,r3,r4,2
const DIVLR: [u8; 4] = [0xa0, 0xc3, 0x20, 0x01]; // bg.divlr r6,r3,r4,0
const DIVLU: [u8; 4] = [0xa0, 0xc3, 0x20, 0x42];
const PUSH: [u8; 2] = [0x84, 0xab]; // bt.push r5
const POP: [u8; 2] = [0x84, 0xca]; // bt.pop r6

#[test]
fn gate_off_leaves_every_form_unmodelled() {
    for code in [&FL1[..], &DIVL, &DIVLR, &PUSH, &POP, &[0x34, 0x61, 0x02]] {
        let (mut cpu, mut map) = machine(code, false);
        assert!(matches!(cpu.step(&mut map), Err(EmuError::UnknownInstruction { .. })), "{code:x?}");
        assert_eq!(cpu.pc, 0xB000_0000);
    }
}

#[test]
fn fl1_is_the_highest_set_bit_one_based() {
    for (v, want) in [(0u32, 0u32), (1, 1), (0x10, 5), (0x8000_0010, 32), (0x0001_0000, 17)] {
        let (mut cpu, mut map) = machine(&FL1, true);
        cpu.r[3] = v;
        cpu.step(&mut map).unwrap();
        assert_eq!((cpu.r[7], cpu.pc), (want, 0xB000_0003), "{v:#x}");
    }
}

#[test]
fn push_goes_down_by_four_and_pop_comes_back() {
    let (mut cpu, mut map) = machine(&[0x84, 0xab, 0x84, 0xca], true);
    (cpu.r[1], cpu.r[5]) = (0x10_0000, 42);
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.r[1], 0x0F_FFFC);
    assert_eq!(map.load(Addr::new(0x0F_FFFC), Width::Word).unwrap(), 42);
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.r[1], cpu.r[6]), (0x10_0000, 42));
}

#[test]
fn divl_truncates_divlr_rounds_half_up_and_zero_stops() {
    let run = |code: &[u8], a: u32, b: u32| {
        let (mut cpu, mut map) = machine(code, true);
        (cpu.r[3], cpu.r[4]) = (a, b);
        cpu.step(&mut map).map(|()| cpu.r[6])
    };
    assert_eq!(run(&DIVL, 100, 8).unwrap(), 50);
    assert_eq!(run(&DIVL, 3, 8).unwrap(), 1, "3 << 2 = 12, 12 / 8 truncates");
    assert_eq!(run(&DIVL, (-3i32) as u32, 8).unwrap(), (-1i32) as u32, "truncates toward zero");
    assert_eq!(run(&DIVLR, 7, 2).unwrap(), 4);
    assert_eq!(run(&DIVLR, (-7i32) as u32, 2).unwrap(), (-3i32) as u32);
    assert_eq!(
        run(&DIVLR, 7, (-2i32) as u32).unwrap(),
        (-3i32) as u32,
        "[I] rounding is symmetric in the divisor sign"
    );
    assert!(matches!(run(&DIVL, 1, 0), Err(EmuError::Stuck(m)) if m.starts_with("division by zero")));
}

#[test]
fn unsigned_divl_forms_divide_and_every_divl_keeps_the_high_quotient_word() {
    let run = |code: &[u8], a: u32, b: u32| {
        let (mut cpu, mut map) = machine(code, true);
        (cpu.r[3], cpu.r[4]) = (a, b);
        cpu.step(&mut map).map(|()| (cpu.r[6], cpu.sprs.get(MUL_HIGH)))
    };
    assert_eq!(run(&DIVLU, 0xffff_ffff, 2).unwrap(), (0xffff_fffe, 1), "(2^32 - 1) * 4 / 2");
    assert_eq!(run(&DIVL, 0x4000_0000, 1).unwrap(), (0, 1), "2^32 does not fit the register");
    assert_eq!(run(&DIVL, (-19i32) as u32, 1).unwrap(), ((-76i32) as u32, 0xffff_ffff));
    assert_eq!(run(&DIVLR, (-243i32) as u32, 16).unwrap().0, (-14i32) as u32, "(-243 + 8) / 16 truncates");
}

#[test]
fn msw_and_mlwz_move_c_plus_two_words_and_wrap_register_numbers() {
    // bn.msw 0x0(r1),r30,1 then bn.mlwz r31,0x0(r1),1: r30, r31, r0 are stored; r31, r0, r1 loaded.
    // encode via the vendor field layout: msw 001101 BBBBB AAAAA KKKKKK cc
    let enc = |op: u32, rb: u32, ra: u32, k: u32, c: u32| (op << 18 | rb << 13 | ra << 8 | k << 2 | c).to_be_bytes();
    let w_msw = enc(0b001101, 30, 1, 0, 1);
    let w_ld = enc(0b001100, 31, 1, 0, 1);
    let mut code = w_msw[1..].to_vec();
    code.extend_from_slice(&w_ld[1..]);
    let (mut cpu, mut map) = machine(&code, true);
    (cpu.r[1], cpu.r[30], cpu.r[31]) = (0x10_0000, 0xAA, 0xBB);
    cpu.step(&mut map).unwrap();
    assert_eq!(map.load(Addr::new(0x10_0000), Width::Word).unwrap(), 0xAA);
    assert_eq!(map.load(Addr::new(0x10_0004), Width::Word).unwrap(), 0xBB);
    assert_eq!(map.load(Addr::new(0x10_0008), Width::Word).unwrap(), 0, "r0 is stored as zero");
    cpu.r[31] = 0;
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.r[31], 0xAA, "mlwz rD = r31 gets the first word");
}
