//! Property tests of the executor through the public API: real encodings (vendor opcode patterns, facts only) run with
//! `Cpu::step`, checked against independent Rust arithmetic.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::unreadable_literal,
    clippy::similar_names,
    clippy::case_sensitive_file_extension_comparisons,
    clippy::cast_precision_loss,
    clippy::indexing_slicing,
    clippy::format_collect,
    clippy::too_many_lines,
    clippy::manual_is_multiple_of
)]

use emu_aeon_exec::{Cpu, CpuMemory};
use emu_bus::{Bus, Ram};
use emu_core::{Addr, Width};
use proptest::prelude::*;

const ADD: &str = "010000DDDDDAAAAABBBBB100";
const SUB: &str = "010000DDDDDAAAAABBBBB101";
const ADDC: &str = "010000DDDDDAAAAABBBBB111";
const SUBB: &str = "010000DDDDDAAAAABBBBB110";
const XOR: &str = "010001DDDDDAAAAABBBBB110";
const SLL: &str = "010011DDDDDAAAAABBBBB100";
const SRL: &str = "010011DDDDDAAAAABBBBB101";
const SRA: &str = "010011DDDDDAAAAABBBBB110";
const SFGTS: &str = "010111AAAAABBBBB---11101";
const SFGTU: &str = "010111AAAAABBBBB---11111";
const SFLES: &str = "010111AAAAABBBBB---10101";
const SFLEU: &str = "010111AAAAABBBBB---10111";
const SW: &str = "111011BBBBBAAAAAWWWWWWWWWWWWWW00";
const LWZ: &str = "111011DDDDDAAAAAWWWWWWWWWWWWWW10";
const SB: &str = "111110BBBBBAAAAAYYYYYYYYYYYYYYYY";

/// Builds the bytes of an instruction from its pattern and the operand fields (letters), most significant bit first.
fn assemble(pattern: &str, fields: &[(char, u32)]) -> Vec<u8> {
    let chars: Vec<char> = pattern.chars().collect();
    let mut bits = String::new();
    for (pos, ch) in chars.iter().enumerate() {
        match ch {
            '0' | '1' => bits.push(*ch),
            '-' | '?' => bits.push('0'),
            letter => {
                let width = chars.iter().filter(|c| *c == letter).count();
                let nth = chars[..pos].iter().filter(|c| *c == letter).count();
                let value = fields.iter().find(|(l, _)| l == letter).map_or(0, |(_, v)| *v);
                bits.push(if value >> (width - 1 - nth) & 1 == 1 { '1' } else { '0' });
            }
        }
    }
    (0..bits.len() / 8).map(|i| u8::from_str_radix(&bits[8 * i..8 * i + 8], 2).unwrap()).collect()
}

struct Rig {
    cpu: Cpu,
    bus: Bus,
}

fn rig() -> Rig {
    let mut bus = Bus::new();
    bus.add_mapped(Box::new(Ram::new(0x10000, 0)), Addr::new(0)).unwrap();
    let mut cpu = Cpu::new();
    cpu.pc = 0x100;
    Rig { cpu, bus }
}

impl Rig {
    fn run(&mut self, pattern: &str, fields: &[(char, u32)]) {
        let code = assemble(pattern, fields);
        for (i, b) in code.iter().enumerate() {
            self.bus.store(Addr::new(self.cpu.pc + i as u32), Width::Byte, u32::from(*b)).unwrap();
        }
        self.cpu.step(&mut self.bus).unwrap();
    }

    fn three(&mut self, pattern: &str, a: u32, b: u32) -> u32 {
        (self.cpu.r[4], self.cpu.r[5]) = (a, b);
        self.run(pattern, &[('D', 3), ('A', 4), ('B', 5)]);
        self.cpu.r[3]
    }

    fn compare(&mut self, pattern: &str, a: u32, b: u32) -> bool {
        (self.cpu.r[4], self.cpu.r[5]) = (a, b);
        self.run(pattern, &[('A', 4), ('B', 5)]);
        self.cpu.f[0] == 1
    }
}

proptest! {
    #[test]
    fn add_and_sub_flag_algebra(a: u32, b: u32) {
        let mut t = rig();
        prop_assert_eq!(t.three(ADD, a, b), a.wrapping_add(b));
        prop_assert_eq!(u64::from(t.cpu.f[1]), (u64::from(a) + u64::from(b)) >> 32);
        prop_assert_eq!(t.three(SUB, a, b), a.wrapping_sub(b));
        prop_assert_eq!(t.cpu.f[1] == 1, a < b);
        prop_assert_eq!(t.cpu.f[2], 0, "OV is not written by add or sub");
        // (a - b) + b == a
        let d = t.three(SUB, a, b);
        prop_assert_eq!(t.three(ADD, d, b), a);
    }

    #[test]
    fn carry_chains_make_a_64_bit_add_and_subtract(a: u64, b: u64) {
        let mut t = rig();
        let lo = t.three(ADD, a as u32, b as u32);
        let hi = { t.cpu.pc += 3; t.three(ADDC, (a >> 32) as u32, (b >> 32) as u32) };
        prop_assert_eq!(u64::from(hi) << 32 | u64::from(lo), a.wrapping_add(b));
        let mut t = rig();
        let lo = t.three(SUB, a as u32, b as u32);
        let hi = { t.cpu.pc += 3; t.three(SUBB, (a >> 32) as u32, (b >> 32) as u32) };
        prop_assert_eq!(u64::from(hi) << 32 | u64::from(lo), a.wrapping_sub(b));
    }

    #[test]
    fn shifts_mask_the_amount_to_five_bits(a: u32, n: u32) {
        let mut t = rig();
        prop_assert_eq!(t.three(SLL, a, n), a << (n & 31));
        prop_assert_eq!(t.three(SRL, a, n), a >> (n & 31));
        prop_assert_eq!(t.three(SRA, a, n), ((a as i32) >> (n & 31)) as u32);
    }

    #[test]
    fn compares_agree_with_rust_ordering_and_are_complementary(a: u32, b: u32) {
        let mut t = rig();
        prop_assert_eq!(t.compare(SFGTU, a, b), a > b);
        prop_assert_eq!(t.compare(SFLEU, a, b), a <= b);
        prop_assert_eq!(t.compare(SFGTS, a, b), (a as i32) > (b as i32));
        prop_assert_eq!(t.compare(SFLES, a, b), (a as i32) <= (b as i32));
        prop_assert_ne!(t.compare(SFGTU, a, b), t.compare(SFLEU, a, b));
        prop_assert_ne!(t.compare(SFGTS, a, b), t.compare(SFLES, a, b));
    }

    #[test]
    fn xor_with_itself_is_zero_and_r0_is_an_ordinary_register(a: u32) {
        let mut t = rig();
        t.cpu.r[0] = a;
        t.run(XOR, &[('D', 6), ('A', 0), ('B', 0)]);
        prop_assert_eq!(t.cpu.r[6], 0);
        t.run(ADD, &[('D', 0), ('A', 0), ('B', 0)]);
        prop_assert_eq!(t.cpu.r[0], a.wrapping_add(a), "r0 is written like any register");
    }

    #[test]
    fn store_then_load_round_trips(value: u32, slot in 0u32..0x100) {
        let mut t = rig();
        t.cpu.r[4] = 0x2000;
        t.cpu.r[5] = value;
        // the word displacement field is in words (the decoder scales it); keep the byte offset a multiple of 4
        t.run(SW, &[('B', 5), ('A', 4), ('W', slot)]);
        t.run(LWZ, &[('D', 3), ('A', 4), ('W', slot)]);
        prop_assert_eq!(t.cpu.r[3], value);
        t.run(SB, &[('B', 5), ('A', 4), ('Y', slot * 4)]);
        prop_assert_eq!(t.bus.load(Addr::new(0x2000 + slot * 4), Width::Byte), Ok(value & 0xff));
    }

    #[test]
    fn step_advances_pc_by_the_instruction_length_and_counts_it(a: u32, b: u32) {
        let mut t = rig();
        t.three(ADD, a, b);
        prop_assert_eq!((t.cpu.pc, t.cpu.icount), (0x103, 1));
    }
}
