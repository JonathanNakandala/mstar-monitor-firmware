//! Property tests: the ALU functions against a bit-level (ripple) reference written here, and the same flags through
//! real instructions on the CPU.
#![allow(
    clippy::unwrap_used,
    clippy::indexing_slicing,
    clippy::many_single_char_names,
    clippy::needless_range_loop,
    clippy::needless_bitwise_bool
)]

use emu_i8051::{Cpu8051, PSW, alu};
use proptest::prelude::*;

const BIT_CY: u8 = 0x80;
const BIT_AC: u8 = 0x40;
const BIT_OV: u8 = 0x04;

/// Full-adder chain; returns the result and the carry out of every bit.
fn ripple_add(a: u8, b: u8, cin: bool) -> (u8, [bool; 8]) {
    let (mut c, mut r, mut out) = (cin, 0u8, [false; 8]);
    for i in 0..8 {
        let (x, y) = ((a >> i) & 1 == 1, (b >> i) & 1 == 1);
        r |= u8::from(x ^ y ^ c) << i;
        c = (x & y) | (c & (x ^ y));
        out[i] = c;
    }
    (r, out)
}

/// Ripple subtractor; returns the result and the borrow out of every bit.
fn ripple_sub(a: u8, b: u8, bin: bool) -> (u8, [bool; 8]) {
    let (mut br, mut r, mut out) = (bin, 0u8, [false; 8]);
    for i in 0..8 {
        let (x, y) = ((a >> i) & 1 == 1, (b >> i) & 1 == 1);
        r |= u8::from(x ^ y ^ br) << i;
        br = (!x & y) | (!(x ^ y) & br);
        out[i] = br;
    }
    (r, out)
}

/// The Intel data sheet's DA A, nibble by nibble.
fn ref_da(a: u8, cy: bool, ac: bool) -> (u8, bool) {
    let (mut lo, mut hi, mut carry) = (a & 0xF, a >> 4, cy);
    if lo > 9 || ac {
        lo += 6;
        if lo > 0xF {
            lo &= 0xF;
            hi += 1;
        }
    }
    if hi > 9 || carry {
        hi += 6;
        if hi > 0xF {
            carry = true;
            hi &= 0xF;
        }
    }
    (hi << 4 | lo, carry)
}

proptest! {
    #[test]
    fn add_matches_ripple(a: u8, b: u8, c: bool) {
        let (r, carries) = ripple_add(a, b, c);
        let (got, f) = alu::add(a, b, c);
        prop_assert_eq!(got, r);
        prop_assert_eq!((f.cy, f.ac, f.ov), (carries[7], carries[3], carries[7] ^ carries[6]));
    }

    #[test]
    fn sub_matches_ripple(a: u8, b: u8, c: bool) {
        let (r, borrows) = ripple_sub(a, b, c);
        let (got, f) = alu::sub(a, b, c);
        prop_assert_eq!(got, r);
        prop_assert_eq!((f.cy, f.ac, f.ov), (borrows[7], borrows[3], borrows[7] ^ borrows[6]));
    }

    #[test]
    fn da_matches_nibble_reference(a: u8, cy: bool, ac: bool) {
        prop_assert_eq!(alu::da(a, cy, ac), ref_da(a, cy, ac));
    }

    #[test]
    fn mul_matches_shift_and_add(a: u8, b: u8) {
        let mut p = 0u16;
        for i in 0..8 {
            if (b >> i) & 1 == 1 {
                p += u16::from(a) << i;
            }
        }
        prop_assert_eq!(alu::mul(a, b), (p as u8, (p >> 8) as u8, p > 0xFF));
    }

    #[test]
    fn div_matches_long_division(a: u8, b in 1u8..) {
        let (mut q, mut rem) = (0u8, 0u16);
        for i in (0..8).rev() {
            rem = rem << 1 | u16::from((a >> i) & 1);
            if rem >= u16::from(b) {
                rem -= u16::from(b);
                q |= 1 << i;
            }
        }
        prop_assert_eq!(alu::div(a, b), (q, rem as u8, false));
        prop_assert_eq!(alu::div(a, 0), (a, 0, true));
    }

    /// The flags the CPU leaves in PSW for ADD A,#imm / ADDC / SUBB equal the reference, other PSW bits untouched.
    #[test]
    fn instructions_set_psw_like_the_reference(op in prop::sample::select(vec![0x24u8, 0x34, 0x94]), a: u8, b: u8, cy: bool, psw: u8) {
        let mut cpu = Cpu8051::new(vec![vec![op, b]]);
        cpu.sfr[usize::from(PSW & 0x7F)] = (psw & !BIT_CY) | if cy { BIT_CY } else { 0 };
        cpu.sfr[0x60] = a; // ACC
        cpu.step().unwrap();
        let carry_in = op != 0x24 && cy;
        let (r, f) = if op == 0x94 { alu::sub(a, b, carry_in) } else { alu::add(a, b, carry_in) };
        let (rr, ripple) = if op == 0x94 { ripple_sub(a, b, carry_in) } else { ripple_add(a, b, carry_in) };
        prop_assert_eq!((r, cpu.sfr[0x60]), (rr, rr));
        let expect = (psw & !(BIT_CY | BIT_AC | BIT_OV))
            | if ripple[7] { BIT_CY } else { 0 }
            | if ripple[3] { BIT_AC } else { 0 }
            | if ripple[7] ^ ripple[6] { BIT_OV } else { 0 };
        prop_assert_eq!(cpu.sfr[usize::from(PSW & 0x7F)], expect);
        prop_assert_eq!(f.cy, ripple[7]);
    }
}
