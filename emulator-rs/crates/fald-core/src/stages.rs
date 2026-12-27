//! The pipeline stages in the firmware's integer arithmetic. Zone values run 0..0xFF00 ("8.8") until
//! the LED copy, which runs 0..0xFFFF. Names follow `fald_sim/algorithm.py`.

use crate::grid::Grid;
use crate::params::{PWM_FULL, Params};

/// SDR brightness to the level word (0x260a7d, 0x27b4e2).
#[must_use]
pub fn brightness_level16(osd: i64, knee: i64, maximum: i64) -> i64 {
    let out = if osd <= 75 { 3 + osd * (knee - 3) / 75 } else { knee + (osd - 75) * (maximum - knee) / 25 };
    (out * 18688 - 56002).div_euclid(125) + 1792
}

/// 0x2d9842 with one statistics block per zone.
#[must_use]
pub fn blend(avg: &Grid, peak: &Grid, a: i64) -> Grid {
    avg.zip(peak, |av, pk| {
        let peak16 = pk << 8;
        let avg16 = (av << 8).min(peak16);
        (avg16 * (8 - a) + a * peak16 + 4) >> 3
    })
}

/// 0x2d8401: 256-entry byte table, linear interpolation on the low byte. `None` is the identity.
#[must_use]
pub fn apply_curve(zones: &Grid, table: Option<&[i64]>) -> Grid {
    let Some(t) = table else { return zones.clone() };
    let at = |i: i64| t.get(usize::try_from(i).unwrap_or(0)).copied().unwrap_or(0);
    zones.map(|z| {
        let (msb, lsb) = (z >> 8, z & 0xFF);
        let (low, high) = (at(msb) << 8, at((msb + 1).min(255)) << 8);
        (high * lsb + low * (256 - lsb)) >> 8
    })
}

/// The weight clamping of the blur style: centre + 2 * the others = 256.
#[must_use]
pub fn clamp_weights(weights: &[i64; 5]) -> [i64; 5] {
    let mut w = *weights;
    let [w0, rest @ ..] = &mut w;
    let mut left = 256 - *w0;
    for v in rest {
        *v = (*v).min(left >> 1);
        left -= 2 * *v;
    }
    *w0 += left;
    w
}

fn blur_axis(grid: &Grid, weights: &[i64; 5], taps: usize, horizontal: bool) -> Grid {
    Grid::from_fn(grid.width(), grid.height(), |x, y| {
        let (xi, yi) = (x as isize, y as isize);
        let centre = grid.at(x, y);
        let mut total = centre * weights[0];
        for (k, &wk) in weights.iter().enumerate().take(taps).skip(1) {
            let step = k as isize;
            let (after, before) = if horizontal {
                (grid.clamped(xi + step, yi), grid.clamped(xi - step, yi))
            } else {
                (grid.clamped(xi, yi + step), grid.clamped(xi, yi - step))
            };
            total += wk * (after + before);
        }
        centre.max((total + 0x80) >> 8)
    })
}

/// 0x2d8e63, bit 6 set: horizontal then vertical blur, each `max`ed with its input.
#[must_use]
pub fn spatial_blur(zones: &Grid, weights: &[i64; 5]) -> Grid {
    let w = clamp_weights(weights);
    let taps = w.iter().rposition(|&v| v != 0).unwrap_or(0) + 1;
    blur_axis(&blur_axis(zones, &w, taps, true), &w, taps, false)
}

/// 0x2d8e63, bit 6 clear: each zone is at least `neighbour - drop[ring]`; a drop of 255 disables a ring. Ring r is
/// the edge of the (2r+1) x (2r+1) square.
#[must_use]
pub fn spatial_rings(zones: &Grid, drops: &[i64; 5]) -> Grid {
    let mut out = zones.clone();
    for dy in -5_isize..=5 {
        for dx in -5_isize..=5 {
            let ring = dx.unsigned_abs().max(dy.unsigned_abs());
            let Some(&drop) = ring.checked_sub(1).and_then(|r| drops.get(r)) else { continue };
            if drop >= 255 {
                continue;
            }
            let drop = drop << 8;
            out = Grid::from_fn(out.width(), out.height(), |x, y| {
                let (sx, sy) = (x as isize + dx, y as isize + dy);
                let inside = sx >= 0 && sy >= 0 && (sx as usize) < zones.width() && (sy as usize) < zones.height();
                let moved = if inside { zones.at(sx as usize, sy as usize) } else { 0 };
                out.at(x, y).max(moved - drop)
            });
        }
    }
    out
}

/// 0x2d9df4.
#[must_use]
pub fn apply_strength(zones: &Grid, strength: i64, min_clamp: i64) -> Grid {
    let s = if strength > 128 { strength + 1 } else { strength };
    zones.map(|z| ((s * z + (256 - s) * 0xFF00 + 128) >> 8).max(min_clamp << 8))
}

/// The LED copy: `(z + (z >> 8)) * global_strength // 255`, or with `flat` one level from `global_strength` alone.
#[must_use]
pub fn led_copy(zones: &Grid, global_strength: i64, flat: bool) -> Grid {
    if flat {
        let level = (global_strength * 0xFFFF / 0xFF) & 0xFFFF;
        return zones.map(|_| level);
    }
    zones.map(|z| ((z + (z >> 8)) * global_strength).div_euclid(255))
}

/// 0x2395bf: per-zone duty 0..1600 and the status word (1: a zone above 1440 after the limit, else 0; stock stores 2 for a
/// limited frame and then always stores 0 or 1 over it).
#[must_use]
pub fn led_duty(zones16: &Grid, p: &Params) -> (Grid, i64) {
    let g = p.level16.div_euclid(255);
    let duty = zones16.map(|z| (g * z).div_euclid(257) * PWM_FULL / 0xFFFF);
    let total = duty.sum();
    let duty = if total > p.budget { duty.map(|d| d * p.budget / total) } else { duty };
    let high = i64::from(duty.max() > 1440);
    (duty, high)
}

/// What the driver chips receive (0..100).
#[must_use]
pub fn led_byte(duty: &Grid) -> Grid {
    duty.map(|d| d >> 4)
}
