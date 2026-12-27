//! A pixel frame (`0x00RRGGBB` words, what softbuffer and minifb take) and the composition of the OSD canvas into it.

use emu_osd::render::Canvas;

/// A frame of `w` x `h` pixels, one `0x00RRGGBB` word each.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Frame {
    /// Width.
    pub w: usize,
    /// Height.
    pub h: usize,
    /// Pixels, row by row.
    pub px: Vec<u32>,
}

impl Frame {
    /// A frame filled with one colour.
    #[must_use]
    pub fn new(w: usize, h: usize, colour: u32) -> Self {
        Self { w, h, px: vec![colour; w * h] }
    }

    /// Fills a rectangle, clipped to the frame.
    pub fn fill(&mut self, x: i32, y: i32, w: i32, h: i32, colour: u32) {
        let (x0, y0) = (x.max(0) as usize, y.max(0) as usize);
        let (x1, y1) = ((x + w).max(0) as usize, (y + h).max(0) as usize);
        for yy in y0..y1.min(self.h) {
            for p in self.px.iter_mut().skip(yy * self.w + x0).take(x1.min(self.w).saturating_sub(x0)) {
                *p = colour;
            }
        }
    }

    /// A 64-bit FNV-1a digest of the pixels and size: a cheap equality check for tests (not a security hash).
    #[must_use]
    pub fn digest(&self) -> u64 {
        let mut h = 0xcbf2_9ce4_8422_2325u64;
        for v in [self.w as u64, self.h as u64].into_iter().chain(self.px.iter().map(|p| u64::from(*p))) {
            h = (h ^ v).wrapping_mul(0x0100_0000_01b3);
        }
        h
    }

    /// The RGBA bytes (alpha 255), for a PNG.
    #[must_use]
    pub fn rgba(&self) -> Vec<u8> {
        self.px.iter().flat_map(|p| [(p >> 16) as u8, (p >> 8) as u8, *p as u8, 255]).collect()
    }
}

/// Which part of the canvas is shown, how much it is shrunk, what shows through where nothing was drawn, and the OSD
/// opacity.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct View {
    /// The shown rectangle of the canvas: x, y, w, h.
    pub crop: [usize; 4],
    /// Integer shrink factor (nearest sample): 1 is the pixels as drawn.
    pub down: usize,
    /// Colour where the canvas has alpha 0 (the video picture is not modelled).
    pub background: u32,
    /// OSD opacity in 1/63 steps over the background (63 or more: opaque). The firmware's GOP alpha level 55 of 63 is the
    /// stock value seen in [I]; the default here is opaque.
    pub opacity: u8,
}

impl View {
    /// The Dell UP2718Q menu block of the 3840 x 2160 canvas, as drawn.
    pub const DELL_MENU: Self = Self { crop: [2405, 1351, 1330, 632], down: 1, background: 0x20_20_28, opacity: 63 };

    /// Size of the frame this view makes.
    #[must_use]
    pub fn size(&self) -> (usize, usize) {
        let d = self.down.max(1);
        (self.crop[2].div_ceil(d), self.crop[3].div_ceil(d))
    }

    /// Composes the canvas into a frame: opaque pixels as drawn (mixed with the background at `opacity`), the rest background.
    #[must_use]
    pub fn compose(&self, c: &Canvas) -> Frame {
        let (w, h) = self.size();
        let d = self.down.max(1);
        let mut f = Frame::new(w, h, self.background);
        let bg = [(self.background >> 16) as u8, (self.background >> 8) as u8, self.background as u8];
        let a = u32::from(self.opacity.min(63));
        for oy in 0..h {
            let sy = self.crop[1] + oy * d;
            for ox in 0..w {
                let sx = self.crop[0] + ox * d;
                let o = 4 * (sy * c.w + sx);
                let Some(p) = c.buf.get(o..o + 4).filter(|p| sx < c.w && p[3] != 0) else { continue };
                let mix = |i: usize| (u32::from(p[i]) * a + u32::from(bg[i]) * (63 - a)) / 63;
                f.px[oy * w + ox] = mix(0) << 16 | mix(1) << 8 | mix(2);
            }
        }
        f
    }
}
