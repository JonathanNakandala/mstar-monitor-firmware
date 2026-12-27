//! Luminance pictures to 8-bit views (`images._tile`): grey = `(clip(lum / white, 0, 1) ** (1 / 2.2)) * 255`.

use crate::optics::{H, W};

/// White level of the main view, cd/m2.
pub const WHITE: f32 = 1200.0;
/// White level of the shadow view (shows halos), cd/m2.
pub const SHADOW_WHITE: f32 = 2.0;

/// Tone-map a luminance picture to grey, truncating like `astype(uint8)`.
#[must_use]
pub fn tone(lum: &[f32], white: f32) -> Vec<u8> {
    let mut lut = [0_u8; 1024];
    for (i, v) in lut.iter_mut().enumerate() {
        *v = ((i as f32 / 1023.0).powf(1.0 / 2.2) * 255.0) as u8;
    }
    lum.iter()
        .map(|&l| {
            let k = (l / white).clamp(0.0, 1.0);
            lut.get((k * 1023.0 + 0.5) as usize).copied().unwrap_or(255)
        })
        .collect()
}

/// Halve a simulation-grid picture in each direction (2x2 box mean).
#[must_use]
pub fn half(grey: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(W * H / 4);
    for y in 0..H / 2 {
        for x in 0..W / 2 {
            let at = |dy: usize, dx: usize| u32::from(grey.get((2 * y + dy) * W + 2 * x + dx).copied().unwrap_or(0));
            out.push(((at(0, 0) + at(0, 1) + at(1, 0) + at(1, 1) + 2) / 4) as u8);
        }
    }
    out
}

/// Two half-size views side by side (`W` wide, `H / 2` high): main left, shadows right.
#[must_use]
pub fn pair(main: &[u8], shadow: &[u8]) -> Vec<u8> {
    let (a, b) = (half(main), half(shadow));
    a.chunks(W / 2).zip(b.chunks(W / 2)).flat_map(|(l, r)| l.iter().chain(r)).copied().collect()
}
