//! The temporal filter (0x2d9670 / 0x2d839d): the rise (`up`) and fall (`down`) constants live here.

use crate::grid::Grid;
use crate::params::{Params, ZONES_X, ZONES_Y};

/// Filter state: the previous output and the previous frame mean.
#[derive(Clone, Debug)]
pub struct TemporalFilter {
    previous: Grid,
    mean: i64,
}

/// The blend strength `k` for a change `diff` between the thresholds `low` and `high`.
fn strength(k: i64, diff: i64, low: i64, high: i64) -> i64 {
    if diff >= high {
        0
    } else if diff <= low {
        k
    } else {
        (k * (high - diff)).div_euclid((high - low).max(1))
    }
}

impl Default for TemporalFilter {
    fn default() -> Self {
        Self::new()
    }
}

impl TemporalFilter {
    /// A filter at rest (previous output all 0, previous mean 0). It takes the grid of the maps it is given.
    #[must_use]
    pub fn new() -> Self {
        Self { previous: Grid::new(ZONES_X, ZONES_Y, 0), mean: 0 }
    }

    /// The previous output.
    #[must_use]
    pub fn previous(&self) -> &Grid {
        &self.previous
    }

    /// The frame mean seen by the latest update.
    #[must_use]
    pub fn mean(&self) -> i64 {
        self.mean
    }

    /// Change of the frame mean since the previous update; records the new mean.
    pub fn observe(&mut self, zones: &Grid) -> i64 {
        let n = zones.len() as i64;
        let mean = (zones.sum() + n / 2).div_euclid(n.max(1));
        let diff = (mean - self.mean).abs();
        self.mean = mean;
        diff
    }

    /// One update.
    pub fn step(&mut self, zones: &Grid, p: &Params) -> Grid {
        let frame_diff = self.observe(zones);
        let (low, high) = (p.low_th << 8, p.high_th << 8);
        let prev = &self.previous;
        let out = Grid::from_fn(zones.width(), zones.height(), |x, y| {
            let (z, pv) = (zones.at(x, y), prev.at(x, y));
            let diff = if p.per_zone { (z - pv).abs() } else { frame_diff };
            let k = if z > pv { p.up } else { p.down };
            let alpha = strength(k, diff, low, high);
            let mixed = (alpha * pv + (256 - alpha) * z + 0x80) >> 8;
            let mixed = if mixed == pv { mixed + (z - mixed).signum() } else { mixed };
            if p.max_speed == 0 {
                mixed
            } else {
                let limit = p.max_speed << 8;
                mixed.max(pv - limit).min(pv + limit)
            }
        });
        self.previous = out.clone();
        out
    }
}
