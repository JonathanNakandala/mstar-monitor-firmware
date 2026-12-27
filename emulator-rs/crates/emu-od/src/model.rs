//! **Assumed** model of the drive code. None of this was seen on hardware or in the chip.
//!
//! * bilinear interpolation between the four table neighbours;
//! * `drive = current + (table - current) * weight / divisor` (divisor 64 is an inference);
//! * no boost when `|current - previous| <= threshold` (meaning of register 16:24 inferred);
//! * a current code of 255 is driven as 255.

use crate::table::{COLS, ROWS, Table, code};

/// Model parameters.
#[derive(Clone, Copy, Debug)]
pub struct Blend {
    /// Register 16:22.
    pub weight: u8,
    /// Assumed full scale of the weight.
    pub divisor: f64,
    /// Assumed threshold in codes (0 switches it off).
    pub threshold: u8,
}

fn index(c: u8, last: usize) -> (usize, usize, f64) {
    let lo = usize::from(c / 8).min(last - 1);
    let hi = lo + 1;
    let (a, b) = (f64::from(code(lo)), f64::from(code(hi)));
    (lo, hi, (f64::from(c) - a) / (b - a))
}

/// Full-strength table value for any pair of codes.
#[must_use]
pub fn target(t: &Table, prev: u8, cur: u8) -> f64 {
    let (p0, p1, fp) = index(prev, ROWS - 1);
    // Column 32 (code 255) is not stored: it is taken as 255.
    let (c0, c1, fc) = index(cur, COLS);
    let at = |p: usize, c: usize| if c >= COLS { 255.0 } else { f64::from(t.at(p, c)) };
    let row = |p: usize| at(p, c0) * (1.0 - fc) + at(p, c1) * fc;
    row(p0) * (1.0 - fp) + row(p1) * fp
}

/// The code the scaler would send for a pixel going from `prev` to `cur`.
#[must_use]
pub fn drive(t: &Table, b: Blend, prev: u8, cur: u8) -> u8 {
    if prev.abs_diff(cur) <= b.threshold {
        return cur;
    }
    let v = f64::from(cur) + (target(t, prev, cur) - f64::from(cur)) * f64::from(b.weight) / b.divisor;
    v.round().clamp(0.0, 255.0) as u8
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn identity_table_never_boosts() {
        let b = Blend { weight: 63, divisor: 64.0, threshold: 0 };
        for p in (0..=255).step_by(5) {
            for c in (0..=255).step_by(3) {
                assert_eq!(drive(&Table::identity(), b, p, c), c);
            }
        }
    }

    #[test]
    fn weight_scales_the_boost() {
        let mut t = Table::identity();
        t.0[0][16] = 192;
        let b = |weight| Blend { weight, divisor: 64.0, threshold: 0 };
        assert_eq!(drive(&t, b(0), 0, 128), 128);
        assert_eq!(drive(&t, b(32), 0, 128), 160);
        assert_eq!(drive(&t, b(64), 0, 128), 192);
    }
}
