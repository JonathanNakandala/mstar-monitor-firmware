//! A small RGBA framebuffer with the operations the ZUI painter needs (port of the reference emulator's `raster`): opaque
//! rectangle fill, 1-bit-alpha bitmap blit with nearest-neighbour stretch, and glyph pixels blended over what is there.
//! Alpha 0 means nothing was drawn (the video shows through). All writes honour a clip rectangle.

use emu_devices::ge::gradient::Ramp;

/// The framebuffer.
pub struct Canvas {
    /// Width in pixels.
    pub w: usize,
    /// Height in pixels.
    pub h: usize,
    /// RGBA bytes.
    pub buf: Vec<u8>,
}

/// A channel as the ARGB1555 buffer stores it, widened again (truncation to 5 bits).
#[must_use]
pub fn q555(v: u32) -> u8 {
    let v = (v >> 3) as u8 & 31;
    (v << 3) | (v >> 2)
}

impl Canvas {
    /// An all-transparent canvas.
    #[must_use]
    pub fn new(w: usize, h: usize) -> Self {
        Self { w, h, buf: vec![0; 4 * w * h] }
    }

    /// Makes everything transparent again.
    pub fn clear(&mut self) {
        self.buf.fill(0);
    }

    /// Clip `(x, y, w, h)` to `clip` (x0, y0, x1, y1) and the canvas: `(x0, y0, x1, y1)`, possibly empty.
    #[must_use]
    pub fn clipped(&self, x: i32, y: i32, w: i32, h: i32, clip: (i32, i32, i32, i32)) -> (i32, i32, i32, i32) {
        let (cx0, cy0) = (clip.0.max(0), clip.1.max(0));
        let (cx1, cy1) = (clip.2.min(self.w as i32), clip.3.min(self.h as i32));
        (x.max(cx0), y.max(cy0), (x + w).min(cx1), (y + h).min(cy1))
    }

    fn at(&self, x: i32, y: i32) -> usize {
        4 * (y as usize * self.w + x as usize)
    }

    /// Opaque fill of the rectangle.
    pub fn fill(&mut self, r: (i32, i32, i32, i32), rgb: [u8; 3], clip: (i32, i32, i32, i32)) {
        let (x0, y0, x1, y1) = self.clipped(r.0, r.1, r.2, r.3, clip);
        if x1 <= x0 || y1 <= y0 {
            return;
        }
        let row: Vec<u8> = (x0..x1).flat_map(|_| [rgb[0], rgb[1], rgb[2], 255]).collect();
        for y in y0..y1 {
            let o = self.at(x0, y);
            self.buf[o..o + row.len()].copy_from_slice(&row);
        }
    }

    /// Fill with a gradient: the opaque colour of each pixel, `r`'s corner being (0, 0) of the ramp.
    pub fn ramp(&mut self, r: (i32, i32, i32, i32), ramp: &Ramp, clip: (i32, i32, i32, i32)) {
        let (x0, y0, x1, y1) = self.clipped(r.0, r.1, r.2, r.3, clip);
        for y in y0..y1 {
            for x in x0..x1 {
                let v = ramp.at(x - r.0, y - r.1);
                let o = self.at(x, y);
                self.buf[o..o + 4].copy_from_slice(&[q555(v >> 16), q555(v >> 8), q555(v), 255]);
            }
        }
    }

    /// Stretches an RGBA source of `sw` x `sh` to the rectangle, nearest neighbour; pixels with alpha 0 are skipped.
    pub fn blit(&mut self, src: &[u8], sw: usize, sh: usize, r: (i32, i32, i32, i32), clip: (i32, i32, i32, i32)) {
        let (x, y, w, h) = r;
        if w <= 0 || h <= 0 || sw == 0 || sh == 0 {
            return;
        }
        let (x0, y0, x1, y1) = self.clipped(x, y, w, h, clip);
        if x1 <= x0 || y1 <= y0 {
            return;
        }
        for yy in y0..y1 {
            let sy = (yy - y) as usize * sh / h as usize;
            for xx in x0..x1 {
                let sx = (xx - x) as usize * sw / w as usize;
                let o = 4 * (sy * sw + sx);
                if let Some(p) = src.get(o..o + 4).filter(|p| p[3] != 0) {
                    let d = self.at(xx, yy);
                    self.buf[d..d + 4].copy_from_slice(p);
                }
            }
        }
    }

    /// One glyph pixel of coverage `a` (0 to 255) over the pixel there: a transparent pixel is all or nothing (1-bit alpha
    /// buffer), an opaque one is blended.
    pub fn blend_px(&mut self, x: i32, y: i32, rgb: [u8; 3], a: u32) {
        let o = self.at(x, y);
        let b = &mut self.buf[o..o + 4];
        if a >= 255 || b[3] == 0 {
            if a >= 85 {
                b.copy_from_slice(&[rgb[0], rgb[1], rgb[2], 255]);
            }
            return;
        }
        let ia = 255 - a;
        for k in 0..3 {
            b[k] = ((u32::from(b[k]) * ia + u32::from(rgb[k]) * a) / 255) as u8;
        }
        b[3] = 255;
    }

    /// The smallest rectangle `(x0, y0, x1, y1)` holding every pixel with alpha, or `None`.
    #[must_use]
    pub fn bounds(&self) -> Option<(usize, usize, usize, usize)> {
        let mut b: Option<(usize, usize, usize, usize)> = None;
        for (i, p) in self.buf.chunks_exact(4).enumerate() {
            if p[3] != 0 {
                let (x, y) = (i % self.w, i / self.w);
                b = Some(
                    b.map_or((x, y, x + 1, y + 1), |(a, c, d, e)| (a.min(x), c.min(y), d.max(x + 1), e.max(y + 1))),
                );
            }
        }
        b
    }

    /// The RGBA bytes of a sub-rectangle (clamped to the canvas), with its width and height.
    #[must_use]
    pub fn crop(&self, r: (usize, usize, usize, usize)) -> (Vec<u8>, usize, usize) {
        let (x0, y0, x1, y1) = (r.0.min(self.w), r.1.min(self.h), r.2.min(self.w), r.3.min(self.h));
        let (w, h) = (x1.saturating_sub(x0), y1.saturating_sub(y0));
        let mut out = Vec::with_capacity(4 * w * h);
        for y in y0..y0 + h {
            out.extend_from_slice(&self.buf[4 * (y * self.w + x0)..4 * (y * self.w + x0 + w)]);
        }
        (out, w, h)
    }
}
