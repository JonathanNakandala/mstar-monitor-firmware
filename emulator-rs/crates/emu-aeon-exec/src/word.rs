//! The word operations the executor's ALU needs, as a trait, so the same pure ALU functions can run over `u32` (here) or
//! over symbolic terms (a later crate, to prove the executor equal to the SLEIGH module).
//!
//! `u32` implements every method with exactly the operations the executor used inline before this trait existed.
//! Conventions fixed by the p-code rules in `translate.py` [C]: logical shifts by the word width or more give 0,
//! arithmetic shift right clamps the amount to `width - 1`, `clz(0)` is all ones (the vendor simulator's -1).
//! Division by zero is not modelled here: the caller must exclude a zero divisor first (it is an exception, `groups::divide_by_zero`).

/// A machine word with the operations of the AEON ALU. `Bit` is the type of a flag or a comparison result.
pub trait Word: Copy {
    /// A one-bit value: `bool` for `u32`.
    type Bit: Copy;
    /// The constant `v` (zero extended to the word width).
    #[must_use]
    fn lit(v: u32) -> Self;
    /// Wrapping addition.
    #[must_use]
    fn add(self, b: Self) -> Self;
    /// Wrapping subtraction.
    #[must_use]
    fn sub(self, b: Self) -> Self;
    /// Wrapping multiplication (low word).
    #[must_use]
    fn mul(self, b: Self) -> Self;
    /// High word of the signed 64-bit product.
    #[must_use]
    fn mulhs(self, b: Self) -> Self;
    /// High word of the unsigned 64-bit product.
    #[must_use]
    fn mulhu(self, b: Self) -> Self;
    /// Signed division, truncating toward zero, `MIN / -1 = MIN`; the divisor must be nonzero.
    #[must_use]
    fn sdiv(self, b: Self) -> Self;
    /// Unsigned division; the divisor must be nonzero.
    #[must_use]
    fn udiv(self, b: Self) -> Self;
    /// Bitwise and.
    #[must_use]
    fn and(self, b: Self) -> Self;
    /// Bitwise or.
    #[must_use]
    fn or(self, b: Self) -> Self;
    /// Bitwise xor.
    #[must_use]
    fn xor(self, b: Self) -> Self;
    /// Bitwise not.
    #[must_use]
    fn not(self) -> Self;
    /// Logical shift left; an amount of the width or more gives 0.
    #[must_use]
    fn shl(self, n: Self) -> Self;
    /// Logical shift right; an amount of the width or more gives 0.
    #[must_use]
    fn shr(self, n: Self) -> Self;
    /// Arithmetic shift right; the amount is clamped to `width - 1`.
    #[must_use]
    fn sar(self, n: Self) -> Self;
    /// Rotate right by `n` modulo the width.
    #[must_use]
    fn ror(self, n: Self) -> Self;
    /// Sign extension of the low byte.
    #[must_use]
    fn sext8(self) -> Self;
    /// Sign extension of the low halfword.
    #[must_use]
    fn sext16(self) -> Self;
    /// One plus the index of the lowest set bit, 0 for 0.
    #[must_use]
    fn ff1(self) -> Self;
    /// Count of leading zero bits, all ones for 0.
    #[must_use]
    fn clz(self) -> Self;
    /// Unsigned carry out of `self + b`.
    #[must_use]
    fn carry(self, b: Self) -> Self::Bit;
    /// Signed overflow of `self + b`.
    #[must_use]
    fn scarry(self, b: Self) -> Self::Bit;
    /// Unsigned `self < b`.
    #[must_use]
    fn ltu(self, b: Self) -> Self::Bit;
    /// Signed `self < b`.
    #[must_use]
    fn lts(self, b: Self) -> Self::Bit;
    /// `self == b`.
    #[must_use]
    fn eq(self, b: Self) -> Self::Bit;
    /// Logical or of two bits.
    #[must_use]
    fn bit_or(x: Self::Bit, y: Self::Bit) -> Self::Bit;
    /// Logical xor of two bits.
    #[must_use]
    fn bit_xor(x: Self::Bit, y: Self::Bit) -> Self::Bit;
    /// Logical not of a bit.
    #[must_use]
    fn bit_not(x: Self::Bit) -> Self::Bit;
    /// The bit as the word 0 or 1.
    #[must_use]
    fn bit_word(x: Self::Bit) -> Self;
}

/// What one ALU operation produces: the result and the optional writes to CY, OV and the multiply high SPR. `None`
/// means the instruction leaves that destination alone.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AluOut<W: Word> {
    /// The value for the destination register.
    pub result: W,
    /// New carry flag, if written.
    pub cy: Option<W::Bit>,
    /// New overflow flag, if written.
    pub ov: Option<W::Bit>,
    /// New value of the multiply high SPR, if written.
    pub mul_high: Option<W>,
}

impl<W: Word> AluOut<W> {
    /// A result that touches no flag and no SPR.
    #[must_use]
    pub fn value(result: W) -> Self {
        Self { result, cy: None, ov: None, mul_high: None }
    }
}

impl Word for u32 {
    type Bit = bool;
    fn lit(v: u32) -> Self {
        v
    }
    fn add(self, b: Self) -> Self {
        self.wrapping_add(b)
    }
    fn sub(self, b: Self) -> Self {
        self.wrapping_sub(b)
    }
    fn mul(self, b: Self) -> Self {
        self.wrapping_mul(b)
    }
    fn mulhs(self, b: Self) -> Self {
        ((i64::from(self as i32) * i64::from(b as i32)) >> 32) as u32
    }
    fn mulhu(self, b: Self) -> Self {
        ((u64::from(self) * u64::from(b)) >> 32) as u32
    }
    fn sdiv(self, b: Self) -> Self {
        (self as i32).wrapping_div(b as i32) as u32
    }
    fn udiv(self, b: Self) -> Self {
        self / b
    }
    fn and(self, b: Self) -> Self {
        self & b
    }
    fn or(self, b: Self) -> Self {
        self | b
    }
    fn xor(self, b: Self) -> Self {
        self ^ b
    }
    fn not(self) -> Self {
        !self
    }
    fn shl(self, n: Self) -> Self {
        self.checked_shl(n).unwrap_or(0)
    }
    fn shr(self, n: Self) -> Self {
        self.checked_shr(n).unwrap_or(0)
    }
    fn sar(self, n: Self) -> Self {
        ((self as i32) >> n.min(31)) as u32
    }
    fn ror(self, n: Self) -> Self {
        self.rotate_right(n)
    }
    fn sext8(self) -> Self {
        i32::from(self as u8 as i8) as u32
    }
    fn sext16(self) -> Self {
        i32::from(self as u16 as i16) as u32
    }
    fn ff1(self) -> Self {
        if self == 0 { 0 } else { self.trailing_zeros() + 1 }
    }
    fn clz(self) -> Self {
        if self == 0 { u32::MAX } else { self.leading_zeros() }
    }
    fn carry(self, b: Self) -> bool {
        self.overflowing_add(b).1
    }
    fn scarry(self, b: Self) -> bool {
        (self as i32).overflowing_add(b as i32).1
    }
    fn ltu(self, b: Self) -> bool {
        self < b
    }
    fn lts(self, b: Self) -> bool {
        (self as i32) < (b as i32)
    }
    fn eq(self, b: Self) -> bool {
        self == b
    }
    fn bit_or(x: bool, y: bool) -> bool {
        x || y
    }
    fn bit_xor(x: bool, y: bool) -> bool {
        x ^ y
    }
    fn bit_not(x: bool) -> bool {
        !x
    }
    fn bit_word(x: bool) -> Self {
        u32::from(x)
    }
}
