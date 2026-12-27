//! The reference emulator-versus-vendor switches.
//!
//! Python has four switches (`bg_bnf`, `bg_bf`, `mul_high`, `mtspr1`), each off in the reference emulator. The Rust core has two
//! (`Quirks::bg_bnf_is_vendor`, `Quirks::mul_sets_high`); measurements turned `bg_bnf_is_vendor` on by
//! default and earlier work turned `mul_sets_high` on (the reference emulator's reading of `bn.mul` needs it OFF), so the reference emulator's `rD == rA` reading of `bg.bnf` needs the switch OFF; for `bg.bf` width and `bg.mtspr1` it has no switch and
//! always behaves like Python's "fixed" setting (the
//! `insn_allowlist.txt` lists the bf encodings). Those tests assert the fixed behaviour, and the Python "off" half is
//! recorded as a constant of what Python does, with the reason it cannot be reproduced here.
//! Every instruction is real machine code run through the decoder and `Cpu::step`: no boot, no dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::unreadable_literal, clippy::cast_possible_truncation)]

use emu_aeon_exec::{Cpu, CpuMemory, Quirks};
use emu_bus::MemoryMap;
use emu_core::{Addr, EmuError, Width};

const MUL_HIGH: u16 = 0x2808;
const SENTINEL: u32 = 0xDEAD_BEEF;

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

/// Run one four-byte `0x35` form (bg.bnf / bg.bf) and return the next pc.
fn branch(word: u32, at: u32, quirks: Quirks, setup: impl FnOnce(&mut Cpu)) -> u32 {
    let (mut cpu, mut map) = machine(&word.to_be_bytes(), at);
    cpu.quirks = quirks;
    setup(&mut cpu);
    cpu.step(&mut map).unwrap();
    cpu.pc
}

fn b111_word(d: u32, a: u32, offset_field: u32) -> u32 {
    0xD400_0000 | d << 21 | a << 16 | offset_field << 3 | 7
}

fn vendor_bnf() -> Quirks {
    Quirks { bg_bnf_is_vendor: true, ..Quirks::default() }
}

/// The the reference emulator's reading of the `bg.bnf` word (`b111 rD,rA`: branch if rD == rA): the default turned off.
fn oracle_bnf() -> Quirks {
    Quirks { bg_bnf_is_vendor: false, ..Quirks::default() }
}

/// `bn.muls`/`bn.mulu` rD,rA,rB (three bytes), run with r3 = a and r7 = b.
fn mul(low: u32, d: u32, a: u32, b: u32, quirks: Quirks) -> Cpu {
    let word = (0x40 << 16) | d << 13 | 3 << 8 | 7 << 3 | low;
    let (mut cpu, mut map) = machine(&word.to_be_bytes()[1..], 0x1000);
    cpu.quirks = quirks;
    (cpu.r[3], cpu.r[7]) = (a, b);
    cpu.sprs.set(MUL_HIGH, SENTINEL);
    cpu.step(&mut map).unwrap();
    cpu
}

fn mtspr1_word(spr: u32, d: u32) -> u32 {
    0xC000_0000 | d << 21 | spr << 5 | 5
}

#[test]
fn only_the_bnf_and_mul_switches_are_on_by_default() {
    let q = Quirks::default();
    assert!(q.bg_bnf_is_vendor, "Vendor bg.bnf (branch if F clear, 23 bits) is the default");
    assert!(q.mul_sets_high, "Signed bn.mul writes the high SPR by default [C: corpus]");
    assert!(!q.bg_bf_is_13_bit && !q.mtspr1_stores_to_memory && !q.ext_insn, "the other switches stay off");
    assert_eq!(Cpu::new().quirks, q, "a new core starts with the default quirks");
    // Python's `with quirks.fixed(...)` scope and KeyError for a bad name have no Rust counterpart (plain struct
    // fields); `RUST_SWITCH` in quirks.py maps bg_bnf and mul_high here and bg_bf and mtspr1 to None.
}

#[test]
fn b111_branches_on_equal_registers_as_the_oracle_does_when_the_bnf_switch_is_off() {
    let word = b111_word(3, 4, 7); // r3, r4, +7
    for flag in [0u8, 1] {
        for equal in [true, false] {
            let next = branch(word, 0x1000, oracle_bnf(), |c| {
                (c.r[3], c.r[4], c.f[0]) = (5, if equal { 5 } else { 6 }, flag);
            });
            assert_eq!(next, if equal { 0x1007 } else { 0x1004 }, "equal={equal} flag={flag}: F is not looked at");
        }
    }
}

#[test]
fn bnf_branches_when_the_flag_is_clear_with_a_23_bit_offset_by_default() {
    let word = 0xD400_0000 | 3 << 21 | 4 << 16 | 0x1234 << 3 | 7; // an offset that needs more than 13 bits
    for flag in [0u8, 1] {
        let setup = |c: &mut Cpu| (c.r[3], c.r[4], c.f[0]) = (5, 5, flag); // equal: the reference emulator branches whatever F is
        let next = branch(word, 0x20_0000, Quirks::default(), setup);
        let offset = (word >> 3) & 0x7F_FFFF;
        assert_eq!(next, if flag == 0 { 0x20_0000 + offset } else { 0x20_0004 }, "flag {flag}");
        // with the switch off the 13-bit target of the module and the register compare are used
        let next = branch(word, 0x20_0000, oracle_bnf(), setup);
        let small = ((word >> 3 & 0x1FFF) as i32) << 19 >> 19;
        assert_eq!(next, 0x20_0000_u32.wrapping_add(small as u32), "flag {flag}");
    }
}

#[test]
fn a_negative_23_bit_offset_is_sign_extended() {
    let word = 0xD400_0000 | 0x7F_FFF0 << 3 | 7; // -16 in 23 bits
    assert_eq!(branch(word, 0x4000, vendor_bnf(), |_| {}), 0x4000 - 16);
}

// Rust has no bg_bf switch and always uses the vendor 23 bits (the "fixed" half). Python's 13-bit reading of the
// same word, recorded from the Python test: `small` below; Rust differs from it by design (insn_allowlist.txt).
#[test]
fn bf_offset_is_23_bits_in_rust_and_differs_from_the_oracles_13() {
    let word = 0xD400_0000 | 0x0F234 << 3 | 3; // bit 15 of the offset field set: only the 23-bit reading includes it
    let small = ((word >> 3 & 0x1FFF) as i32) << 19 >> 19; // what Python without the switch uses
    let wide = word >> 3 & 0x7F_FFFF;
    assert_ne!(small as u32, wide);
    for flag in [0u8, 1] {
        let next = branch(word, 0x30_0000, Quirks::default(), |c| c.f[0] = flag);
        assert_eq!(next, if flag == 1 { 0x30_0000 + wide } else { 0x30_0004 }, "flag {flag}");
        assert_ne!(next, 0x30_0000_u32.wrapping_add(small as u32), "not the old 13-bit target");
    }
}

#[test]
fn bf_with_a_small_offset_branches_the_same_in_both_readings() {
    let word = 0xD400_0000 | 0x40 << 3 | 3;
    for q in [Quirks::default(), vendor_bnf()] {
        assert_eq!(branch(word, 0x1000, q, |c| c.f[0] = 1), 0x1040);
    }
}

#[test]
fn the_signed_multiply_writes_the_high_word_only_when_the_switch_is_on() {
    for (a, b) in [(0xFFFF_FFFF_u32, 2_u32), (0x8000_0000, 0x8000_0000), (7, 6), (0x7FFF_FFFF, 0xFFFF_FFFE)] {
        for fixed in [false, true] {
            let cpu = mul(3, 3, a, b, Quirks { mul_sets_high: fixed, ..Quirks::default() });
            assert_eq!(cpu.r[3], a.wrapping_mul(b), "the low word is the same in both");
            if fixed {
                let high = (i64::from(a as i32) * i64::from(b as i32)) >> 32;
                assert_eq!(cpu.sprs.get(MUL_HIGH), high as u32, "a={a:#x} b={b:#x}");
            } else {
                // Python: `0x2808 not in cpu.sprs`; Rust's file holds every SPR, so the sentinel must survive
                assert_eq!(cpu.sprs.get(MUL_HIGH), SENTINEL, "a={a:#x} b={b:#x}");
            }
        }
    }
}

/// `bg.mfspr1 rD,spr` (opcode 0xC, low bits 0111).
fn mfspr1_word(spr: u32, d: u32) -> u32 {
    0xC000_0000 | d << 21 | spr << 5 | 7
}

/// [C: corpus, vendor GCC at -O1/-O2/-Os, 66 vectors in `mulwide_s`/`mulhi_i32`]: `bn.mul r4,r4,r3` then
/// `bg.mfspr1 r5,0x2808` is how vendor-compiled code widens a signed 32x32 product, so with the default quirks r5 must
/// be the high word. The vendor simulator agrees [C]; the Rust default used to leave the stale SPR value [C].
#[test]
fn bn_mul_then_mfspr1_2808_yields_the_high_word_by_default() {
    // reproducer: mulwide_s(3, 0x8DCC5504) = 0xFFFFFFFE_A964FF0C
    let (a, b) = (3_u32, 0x8DCC_5504_u32);
    let mul: u32 = (0x40 << 16) | 4 << 13 | 4 << 8 | 3 << 3 | 3; // bn.muls r4,r4,r3 (three bytes)
    let mut code = mul.to_be_bytes()[1..].to_vec();
    code.extend(mfspr1_word(MUL_HIGH.into(), 5).to_be_bytes());
    let (mut cpu, mut map) = machine(&code, 0x1000);
    assert!(cpu.quirks.mul_sets_high, "default");
    (cpu.r[4], cpu.r[3]) = (b, a);
    cpu.sprs.set(MUL_HIGH, 0x11); // stale value from earlier code, as seen
    cpu.step(&mut map).unwrap();
    cpu.step(&mut map).unwrap();
    let product = i64::from(a as i32) * i64::from(b as i32);
    assert_eq!(cpu.r[4], product as u32, "low word");
    assert_eq!(cpu.r[5], (product >> 32) as u32, "high word read back through SPR 0x2808");
    assert_eq!(cpu.r[5], 0xFFFF_FFFE);
}

#[test]
fn the_unsigned_multiply_always_writes_the_high_word() {
    for fixed in [false, true] {
        let cpu = mul(2, 5, 0xFFFF_FFFF, 2, Quirks { mul_sets_high: fixed, ..Quirks::default() });
        // r5 = r3 * r7 here: the helper fixes rA = r3, rB = r7, which hold a and b
        assert_eq!(cpu.r[5], 0xFFFF_FFFE);
        assert_eq!(cpu.sprs.get(MUL_HIGH), 1, "the sentinel is replaced");
    }
}

// Rust always writes the SPR (the "fixed" half). The other half (memory write, no SPR write) cannot run here.
#[test]
fn mtspr1_writes_the_spr_and_leaves_memory_alone() {
    let (mut cpu, mut map) = machine(&mtspr1_word(0x4800, 6).to_be_bytes(), 0x30_000B);
    cpu.r[6] = 0x1234_5678;
    let before = map.load(Addr::new(0x4800), Width::Word).unwrap();
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.sprs.get(0x4800), 0x1234_5678);
    assert_eq!(cpu.sprs.write_counts().get(&0x4800), Some(&1));
    assert_eq!(map.load(Addr::new(0x4800), Width::Word).unwrap(), before, "the reference emulator writes here instead");
}

#[test]
fn mtspr1_to_an_unknown_spr_stops_the_run() {
    let (mut cpu, mut map) = machine(&mtspr1_word(0x2AA, 6).to_be_bytes(), 0x30_000B);
    assert!(matches!(cpu.step(&mut map), Err(EmuError::UnknownRegister(a)) if a.get() == 0x2AA));
}

#[test]
fn the_switches_python_names_exist_as_fields() {
    let q = Quirks { bg_bnf_is_vendor: true, mul_sets_high: true, ..Quirks::default() };
    assert!(q.bg_bnf_is_vendor && q.mul_sets_high);
}
