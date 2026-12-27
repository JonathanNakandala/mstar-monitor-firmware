//! Table edits that keep the diagonal and the drive direction by construction.
#![allow(clippy::indexing_slicing)] // loops over the fixed grid

use crate::table::{COLS, ROWS, Table, code};

/// Changes to the boost (`table - current`), rises and falls apart.
#[derive(Clone, Copy, Debug)]
pub struct Edit {
    /// Factor on the boost of rising transitions.
    pub rise: f64,
    /// Factor on the boost of falling transitions.
    pub fall: f64,
    /// Largest rise boost kept, in codes.
    pub cap_up: u8,
    /// Largest fall boost kept, in codes.
    pub cap_down: u8,
}

impl Default for Edit {
    fn default() -> Self {
        Self { rise: 1.0, fall: 1.0, cap_up: 255, cap_down: 255 }
    }
}

impl Edit {
    /// The edited table. Negative factors are taken as 0; cells on the diagonal are left alone.
    #[must_use]
    pub fn apply(&self, t: &Table) -> Table {
        let mut out = t.clone();
        for p in 0..ROWS {
            for c in 0..COLS {
                if p == c {
                    continue;
                }
                let target = f64::from(code(c));
                let boost = f64::from(t.at(p, c)) - target;
                let new = if c > p {
                    (boost * self.rise.max(0.0)).clamp(0.0, f64::from(self.cap_up))
                } else {
                    (boost * self.fall.max(0.0)).clamp(-f64::from(self.cap_down), 0.0)
                };
                out.0[p][c] = (target + new).round().clamp(0.0, 255.0) as u8;
            }
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_zero_factor_gives_the_identity_outside_the_diagonal() {
        let mut t = Table::identity();
        t.0[0][16] = 200;
        t.0[32][16] = 20;
        let e = Edit { rise: 0.0, fall: 0.0, ..Edit::default() };
        assert_eq!(e.apply(&t), Table::identity());
        let capped = Edit { cap_up: 10, cap_down: 4, ..Edit::default() }.apply(&t);
        assert_eq!((capped.at(0, 16), capped.at(32, 16)), (138, 124));
        assert_eq!(Edit::default().apply(&t), t);
    }
}
