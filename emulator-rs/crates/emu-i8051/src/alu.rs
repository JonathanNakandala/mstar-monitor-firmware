//! The arithmetic of ADD, ADDC, SUBB, DA, MUL and DIV as pure functions (also the unit the property tests
//! check against a bit-level reference). Flags follow the MCS-51 definition [C: Python `i8051.py` computes the same
//! values by integer arithmetic].

/// The PSW flags an arithmetic instruction defines.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Flags {
    /// Carry (borrow for SUBB).
    pub cy: bool,
    /// Auxiliary carry (carry or borrow out of bit 3).
    pub ac: bool,
    /// Signed overflow.
    pub ov: bool,
}

fn signed(v: u8) -> i16 {
    i16::from(v as i8)
}

/// `a + b + carry_in` (ADD uses a `carry_in` of false).
#[must_use]
pub fn add(a: u8, b: u8, carry_in: bool) -> (u8, Flags) {
    let c = u16::from(carry_in);
    let total = u16::from(a) + u16::from(b) + c;
    let ac = u16::from(a & 15) + u16::from(b & 15) + c > 15;
    let wide = signed(a) + signed(b) + c as i16;
    (total as u8, Flags { cy: total > 0xFF, ac, ov: !(-128..128).contains(&wide) })
}

/// `a - b - borrow_in`.
#[must_use]
pub fn sub(a: u8, b: u8, borrow_in: bool) -> (u8, Flags) {
    let c = i16::from(borrow_in);
    let total = i16::from(a) - i16::from(b) - c;
    let ac = i16::from(a & 15) - i16::from(b & 15) - c < 0;
    let wide = signed(a) - signed(b) - c;
    (total as u8, Flags { cy: total < 0, ac, ov: !(-128..128).contains(&wide) })
}

/// Decimal adjust of `a` given the carry and auxiliary carry; returns the new accumulator and carry.
#[must_use]
pub fn da(a: u8, cy: bool, ac: bool) -> (u8, bool) {
    let mut total = u16::from(a);
    if a & 15 > 9 || ac {
        total += 6;
    }
    if total >> 4 > 9 || cy || total > 0xFF {
        total += 0x60;
    }
    (total as u8, cy || total > 0xFF)
}

/// `MUL AB`: returns (low byte for A, high byte for B, OV); CY is always cleared.
#[must_use]
pub fn mul(a: u8, b: u8) -> (u8, u8, bool) {
    let p = u16::from(a) * u16::from(b);
    (p as u8, (p >> 8) as u8, p > 0xFF)
}

/// `DIV AB`: returns (quotient for A, remainder for B, OV). Division by zero leaves A and B alone and sets OV;
/// CY is always cleared.
#[must_use]
pub fn div(a: u8, b: u8) -> (u8, u8, bool) {
    match a.checked_div(b) {
        Some(q) => (q, a % b, false),
        None => (a, b, true),
    }
}
