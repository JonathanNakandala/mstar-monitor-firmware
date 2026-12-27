//! The three flag bytes `Cpu.f`, as in the Python core.
//!
//! The SLEIGH register file defines three one-byte registers at offset 0x100000, in this order: `F CY OV`
//! (`ghidra-aeon/data/languages/aeon.slaspec`); `translate.py` maps them to `f[0..3]` [C]. Each holds 0 or 1.
//!
//! * `F` (index 0): the compare flag; set by every `sf*` instruction, read by `bf`/`bnf` and the conditional moves.
//! * `CY` (index 1): carry or borrow; set by `add`, `addi`, `sub`, `addc`, `subb`, `addic` (see [`crate::groups::alu`]).
//! * `OV` (index 2): signed overflow; written only by `bg.addic`, as in the SLEIGH module (`fullAdd`) [C].
//!
//! The comparison with the vendor simulator covered F, CY and the 32 registers but not OV, so OV is the
//! weakest-evidenced of the three [I].

/// Index of the compare flag in `Cpu.f`.
pub const F: usize = 0;
/// Index of the carry flag in `Cpu.f`.
pub const CY: usize = 1;
/// Index of the overflow flag in `Cpu.f`.
pub const OV: usize = 2;

/// `value` as a flag byte.
#[must_use]
pub const fn bit(value: bool) -> u8 {
    value as u8
}

/// Unsigned carry out of `a + b`.
#[must_use]
pub const fn carry(a: u32, b: u32) -> bool {
    a.overflowing_add(b).1
}

/// Signed overflow of `a + b`.
#[must_use]
pub const fn scarry(a: u32, b: u32) -> bool {
    (a as i32).overflowing_add(b as i32).1
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn carry_and_overflow() {
        assert!(carry(u32::MAX, 1));
        assert!(!carry(1, 2));
        assert!(scarry(0x7fff_ffff, 1));
        assert!(!scarry(0xffff_ffff, 1));
        assert!(scarry(0x8000_0000, 0x8000_0000));
    }
}
