//! The panel picture from the enabled windows: nearest-pixel scaling, colour key, window and pixel alpha, later GOPs
//! over earlier ones. The scaler's real filter and the GOP priority register are not modelled.

// a, r, g, b are the domain's own names.
#![allow(clippy::many_single_char_names)]

use super::{Format, Gop, Layer};
use crate::ge::pixel;

/// Largest panel side composed (a guard against garbage registers).
pub const MAX_SIDE: u32 = 8192;

/// An RGBA picture of the OSD plane; alpha 0 means the video shows.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Screen {
    /// Pixels per row.
    pub width: u32,
    /// Rows.
    pub height: u32,
    /// `width * height` RGBA pixels, straight alpha.
    pub rgba: Vec<u8>,
}

/// The ARGB value of one stored pixel.
fn argb(format: Format, p: &[u8], palette: &[u32; 256]) -> u32 {
    let half = || match p {
        [lo, hi] => u32::from(u16::from_le_bytes([*lo, *hi])),
        _ => 0,
    };
    match (format, p) {
        (Format::I8, [i]) => palette.get(usize::from(*i)).copied().unwrap_or(0),
        (Format::Argb8888, [b, g, r, a]) => u32::from_le_bytes([*b, *g, *r, *a]),
        (Format::Argb1555, _) => pixel::expand(pixel::ARGB1555, half()),
        (Format::Argb4444, _) => pixel::expand(pixel::ARGB4444, half()),
        (Format::Rgb565, _) => pixel::expand(pixel::RGB565, half()),
        _ => 0,
    }
}

/// The colour a layer puts on screen for a source pixel, or `None` if it is transparent.
fn shown(layer: &Layer, c: u32) -> Option<[u8; 4]> {
    let [a, r, g, b] = c.to_be_bytes();
    if layer.key == Some(c & 0x00ff_ffff) {
        return None;
    }
    let coefficient = u32::from(layer.coefficient);
    let alpha = if layer.pixel_alpha { (u32::from(a) * coefficient + 127) / 255 } else { coefficient };
    (alpha > 0).then_some([r, g, b, alpha as u8])
}

/// `src` over `dst`, both straight alpha.
fn over(dst: &mut [u8], src: [u8; 4]) {
    let [r, g, b, a] = src;
    let [dr, dg, db, da] = dst else { return };
    let (a32, da32) = (u32::from(a), u32::from(*da));
    let below = da32 * (255 - a32) / 255;
    let total = a32 + below;
    if total == 0 {
        return;
    }
    let mix = |s: u8, d: u8| ((u32::from(s) * a32 + u32::from(d) * below + total / 2) / total) as u8;
    (*dr, *dg, *db, *da) = (mix(r, *dr), mix(g, *dg), mix(b, *db), total as u8);
}

/// Output pixels covered by `n` source pixels.
fn scaled(n: u32, (to, from): (u64, u64)) -> u32 {
    u32::try_from(u64::from(n) * to / from.max(1)).unwrap_or(MAX_SIDE).min(MAX_SIDE)
}

/// The source pixel shown at output offset `i`.
fn source(i: u32, (to, from): (u64, u64)) -> u32 {
    u32::try_from(u64::from(i) * from / to.max(1)).unwrap_or(0)
}

/// Whether every byte the layer would show still holds `fill`.
fn unwritten(l: &Layer, read: &mut impl FnMut(u32, usize) -> Option<Vec<u8>>, fill: u8) -> bool {
    let bytes = l.format.bytes();
    (0..l.size.1.min(MAX_SIDE)).all(|row| {
        let first = l.src.1.wrapping_add(row).wrapping_mul(l.pitch).wrapping_add(l.src.0);
        let at = first.wrapping_mul(bytes).wrapping_add(l.base);
        read(at, l.size.0.min(MAX_SIDE) as usize * bytes as usize).is_some_and(|r| r.iter().all(|b| *b == fill))
    })
}

impl Gop {
    /// As [`Gop::screen`], but a window whose shown pixels all still hold `fill` (the emulator's DRAM before anything
    /// wrote it) is left out, and its buffer address is returned: that is not a picture the firmware made.
    pub fn screen_without_fill(
        &self,
        mut read: impl FnMut(u32, usize) -> Option<Vec<u8>>,
        fill: u8,
    ) -> (Screen, Vec<u32>) {
        let blank: Vec<Layer> =
            self.layers().into_iter().filter_map(Result::ok).filter(|l| unwritten(l, &mut read, fill)).collect();
        let screen = self.screen_of(&mut read, |l| !blank.contains(l));
        let mut bases: Vec<u32> = blank.iter().map(|l| l.base).collect();
        bases.dedup();
        (screen, bases)
    }

    /// The panel picture now. `read(address, length)` reads DRAM; a row it cannot read is left out. The canvas is the
    /// output plane, widened to the windows when a second GOP reaches further.
    pub fn screen(&self, mut read: impl FnMut(u32, usize) -> Option<Vec<u8>>) -> Screen {
        self.screen_of(&mut read, |_| true)
    }

    fn screen_of(&self, read: &mut impl FnMut(u32, usize) -> Option<Vec<u8>>, draw: impl Fn(&Layer) -> bool) -> Screen {
        let layers: Vec<Layer> = self.layers().into_iter().filter_map(Result::ok).collect();
        let split = layers.len() > 1;
        let mut size = self.plane();
        for l in &layers {
            if split || size.0 == 0 || size.1 == 0 {
                size.0 = size.0.max(l.at.0.saturating_add(scaled(l.size.0, l.scale_x)));
                size.1 = size.1.max(l.at.1.saturating_add(scaled(l.size.1, l.scale_y)));
            }
        }
        let (width, height) = (size.0.min(MAX_SIDE), size.1.min(MAX_SIDE));
        let mut rgba = vec![0u8; width as usize * height as usize * 4];
        for l in layers.iter().filter(|l| draw(l)) {
            let Some(palette) = self.palette(l.gop) else { continue };
            let bytes = l.format.bytes();
            let (out_w, out_h) = (scaled(l.size.0, l.scale_x), scaled(l.size.1, l.scale_y));
            let mut row = (u32::MAX, Vec::new());
            for y in 0..out_h.min(height.saturating_sub(l.at.1)) {
                let line = l.src.1.saturating_add(source(y, l.scale_y));
                if row.0 != line {
                    let at = line.wrapping_mul(l.pitch).wrapping_add(l.src.0).wrapping_mul(bytes).wrapping_add(l.base);
                    row = (line, read(at, l.size.0.min(MAX_SIDE) as usize * bytes as usize).unwrap_or_default());
                }
                let start = ((l.at.1 + y) as usize * width as usize + l.at.0 as usize) * 4;
                let span = out_w.min(width.saturating_sub(l.at.0)) as usize * 4;
                let Some(out) = rgba.get_mut(start..start + span) else { continue };
                for (x, dst) in (0u32..).zip(out.as_chunks_mut::<4>().0) {
                    let i = source(x, l.scale_x) as usize * bytes as usize;
                    let Some(p) = row.1.get(i..i + bytes as usize) else { continue };
                    if let Some(c) = shown(l, argb(l.format, p, palette)) {
                        over(dst, c);
                    }
                }
            }
        }
        Screen { width, height, rgba }
    }
}
