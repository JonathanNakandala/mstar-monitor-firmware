//! The two switches the Rust core lacked (`bg.bf` width, `bg.mtspr1` target) and the `ext_insn` gate.
//!
//! Defaults are the behaviour before (bg.bf 23 bits, mtspr1 writes the SPR, extension instructions off); each switch
//! on gives the other reading. The `bg.bf` width is [U] on silicon (no real-code use in any image), so the tests
//! pin both readings and choose neither. Real machine code through the decoder and `Cpu::step`: no boot, no dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::unreadable_literal, clippy::cast_possible_truncation)]

use emu_aeon_exec::{Cpu, CpuMemory, Quirks};
use emu_bus::MemoryMap;
use emu_core::{Addr, EmuError, Width};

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

fn bf(word: u32, at: u32, q: Quirks, flag: u8) -> u32 {
    let (mut cpu, mut map) = machine(&word.to_be_bytes(), at);
    cpu.quirks = q;
    cpu.f[0] = flag;
    cpu.step(&mut map).unwrap();
    cpu.pc
}

fn bf_word(offset_field: u32) -> u32 {
    0xD400_0000 | offset_field << 3 | 3
}

fn narrow() -> Quirks {
    Quirks { bg_bf_is_13_bit: true, ..Quirks::default() }
}

fn mtspr1_word(spr: u32, d: u32) -> u32 {
    0xC000_0000 | d << 21 | spr << 5 | 5
}

#[test]
fn every_switch_including_the_new_ones_is_off_by_default_except_the_o01_bnf_and_ovs1_mul_switches() {
    let q = Quirks::default();
    assert!(!q.bg_bf_is_13_bit && !q.mtspr1_stores_to_memory && !q.ext_insn);
    // `bg_bnf_is_vendor`, `mul_sets_high` and `sr_flag_mirror` default on; every other name is off
    assert!(
        Quirks::NAMES
            .iter()
            .all(|n| q.get(n) == Some(matches!(*n, "bg_bnf_is_vendor" | "mul_sets_high" | "sr_flag_mirror")))
    );
    assert_eq!(Cpu::new().quirks, q);
}

#[test]
fn set_and_get_by_name_round_trip_and_refuse_unknown_names() {
    let mut q = Quirks::default();
    for name in Quirks::NAMES {
        assert!(q.set(name, true), "{name}");
        assert_eq!(q.get(name), Some(true), "{name}");
    }
    assert!(q.bg_bf_is_13_bit && q.mtspr1_stores_to_memory && q.ext_insn && q.bg_bnf_is_vendor && q.mul_sets_high);
    assert!(q.set("ext_insn", false) && !q.ext_insn);
    assert!(!q.set("bg_bf", true) && q.get("bg_bf").is_none(), "unknown names change nothing");
}

// Evidence table: the widths differ only when bits 16..25 of the instruction (offset bits 13..22) are set, that is
// for targets beyond +-4 KiB. Within 4 KiB both readings give the same target.
#[test]
fn bg_bf_default_is_23_bits_and_the_switch_gives_13() {
    let word = bf_word(0x0F234); // offset-field bit 15 set: only the 23-bit reading includes it
    let wide = word >> 3 & 0x7F_FFFF;
    let small = ((word >> 3 & 0x1FFF) as i32) << 19 >> 19;
    assert_ne!(small as u32, wide);
    assert_eq!(bf(word, 0x30_0000, Quirks::default(), 1), 0x30_0000 + wide);
    assert_eq!(bf(word, 0x30_0000, narrow(), 1), 0x30_0000_u32.wrapping_add(small as u32));
    for q in [Quirks::default(), narrow()] {
        assert_eq!(bf(word, 0x30_0000, q, 0), 0x30_0004, "F clear: not taken under either width");
    }
}

#[test]
fn bg_bf_widths_agree_within_4_kib_and_differ_beyond() {
    // (offset field, do the two widths give the same target?): bit 12 of the field is the 13-bit sign
    for (field, same) in
        [(0x40, true), (0x0FF0, true), (0x7F_FFF0, true), (0x1FF0, false), (0x1000, false), (0x2040, false)]
    {
        let word = bf_word(field);
        let (a, b) = (bf(word, 0x4000, Quirks::default(), 1), bf(word, 0x4000, narrow(), 1));
        assert_eq!(a == b, same, "field {field:#x}: 23-bit {a:#x}, 13-bit {b:#x}");
    }
    // a negative 13-bit offset (-16) and the all-ones 23-bit form agree: sign extension reaches the same value
    let word = bf_word(0x1FF0);
    assert_eq!(bf(word, 0x4000, narrow(), 1), 0x4000 - 16);
    assert_eq!(bf(bf_word(0x7F_FFF0), 0x4000, Quirks::default(), 1), 0x4000 - 16);
}

#[test]
fn bg_bf_switch_leaves_bnf_alone() {
    let word = 0xD400_0000 | 0x40 << 3 | 7; // low bits 111, vendor bnf with the vendor switch
    let on = Quirks { bg_bf_is_13_bit: true, ..Quirks::default() };
    let off = Quirks::default();
    assert_eq!(bf(word, 0x1000, on, 0), bf(word, 0x1000, off, 0));
}

#[test]
fn mtspr1_default_writes_the_spr_and_the_switch_stores_to_memory_like_the_oracle() {
    let q = Quirks { mtspr1_stores_to_memory: true, ..Quirks::default() };
    let (mut cpu, mut map) = machine(&mtspr1_word(0x4800, 6).to_be_bytes(), 0x30_000B);
    cpu.r[6] = 0x1234_5678;
    let before = map.load(Addr::new(0x4800), Width::Word).unwrap();
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.sprs.get(0x4800), 0x1234_5678, "default: SPR written");
    assert_eq!(map.load(Addr::new(0x4800), Width::Word).unwrap(), before, "default: memory untouched");

    let (mut cpu, mut map) = machine(&mtspr1_word(0x4800, 6).to_be_bytes(), 0x30_000B);
    cpu.quirks = q;
    cpu.r[6] = 0x1234_5678;
    cpu.step(&mut map).unwrap();
    assert_eq!(map.load(Addr::new(0x4800), Width::Word).unwrap(), 0x1234_5678, "reference: word store at address n");
    assert_eq!(cpu.sprs.write_counts().get(&0x4800), None, "reference: no SPR write");
    assert_eq!(cpu.pc, 0x30_000F);
}

#[test]
fn mtspr1_to_an_unknown_spr_stops_by_default_but_not_with_the_oracle_switch() {
    let (mut cpu, mut map) = machine(&mtspr1_word(0x2AA, 6).to_be_bytes(), 0x30_000B);
    assert!(matches!(cpu.step(&mut map), Err(EmuError::UnknownRegister(a)) if a.get() == 0x2AA));
    let (mut cpu, mut map) = machine(&mtspr1_word(0x2AA, 6).to_be_bytes(), 0x30_000B);
    cpu.quirks.mtspr1_stores_to_memory = true;
    cpu.r[6] = 7;
    cpu.step(&mut map).unwrap();
    assert_eq!(map.load(Addr::new(0x2AA), Width::Word).unwrap(), 7);
}

#[test]
fn ext_insn_is_a_plain_gate_that_changes_nothing_yet() {
    // No extension instruction is implemented under the gate: with it on, existing behaviour is identical.
    let word = bf_word(0x40);
    let on = Quirks { ext_insn: true, ..Quirks::default() };
    assert_eq!(bf(word, 0x1000, on, 1), bf(word, 0x1000, Quirks::default(), 1));
}
