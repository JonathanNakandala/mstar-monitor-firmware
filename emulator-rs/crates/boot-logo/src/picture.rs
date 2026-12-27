//! Pictures: the user's PNG, scaling it into a frame, the fade ramp, the two pixel formats, and an original test card.

use crate::container::{Bitmap, Container, Format};
use crate::{Error, Result};

/// An 8-bit RGBA picture.
#[derive(Debug, Clone)]
pub struct Picture {
    /// Width.
    pub width: usize,
    /// Height.
    pub height: usize,
    /// `width * height * 4` bytes.
    pub rgba: Vec<u8>,
}

fn bad(e: impl std::fmt::Display) -> Error {
    Error::Picture(e.to_string())
}

impl Picture {
    /// Reads a PNG of any colour type and depth (16 bit is cut to 8).
    ///
    /// # Errors
    /// Bytes that are not a readable PNG.
    pub fn from_png(bytes: &[u8]) -> Result<Self> {
        let mut decoder = png::Decoder::new(bytes);
        decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
        let mut reader = decoder.read_info().map_err(bad)?;
        let info = reader.info();
        if info.width > 8192 || info.height > 8192 {
            return Err(Error::Picture("larger than 8192 pixels".into()));
        }
        let mut buf = vec![0; reader.output_buffer_size()];
        let frame = reader.next_frame(&mut buf).map_err(bad)?;
        let pixels = buf.get(..frame.buffer_size()).ok_or_else(|| bad("short frame"))?;
        let rgba = match frame.color_type {
            png::ColorType::Rgba => pixels.to_vec(),
            png::ColorType::Rgb => pixels.as_chunks::<3>().0.iter().flat_map(|&[r, g, b]| [r, g, b, 255]).collect(),
            png::ColorType::Grayscale => pixels.iter().flat_map(|&v| [v, v, v, 255]).collect(),
            png::ColorType::GrayscaleAlpha => {
                pixels.as_chunks::<2>().0.iter().flat_map(|&[v, a]| [v, v, v, a]).collect()
            }
            png::ColorType::Indexed => return Err(bad("indexed PNG was not expanded")),
        };
        Ok(Self { width: frame.width as usize, height: frame.height as usize, rgba })
    }

    /// Scaled to fit `w` by `h` keeping the shape (area average), centred on a transparent ground.
    #[must_use]
    pub fn fit(&self, w: usize, h: usize) -> Self {
        // Compare the two scales by cross-multiplying: whole numbers only.
        let (dw, dh) = if w * self.height <= h * self.width {
            (w, (self.height * w + self.width / 2) / self.width.max(1))
        } else {
            ((self.width * h + self.height / 2) / self.height.max(1), h)
        };
        let (dw, dh) = (dw.clamp(1, w), dh.clamp(1, h));
        let (left, top) = ((w - dw) / 2, (h - dh) / 2);
        let mut rgba = vec![0u8; w * h * 4];
        let source = self.rgba.as_chunks::<4>().0;
        for (y, line) in rgba.as_chunks_mut::<4>().0.chunks_exact_mut(w).skip(top).take(dh).enumerate() {
            let (y0, y1) = span(y, dh, self.height);
            for (x, out) in line.iter_mut().skip(left).take(dw).enumerate() {
                let (x0, x1) = span(x, dw, self.width);
                // Colour is weighted by alpha, so transparent pixels do not darken the edges.
                let (mut red, mut green, mut blue, mut alpha) = (0u64, 0u64, 0u64, 0u64);
                for row in source.chunks_exact(self.width.max(1)).take(y1).skip(y0) {
                    for &[r, g, b, a] in row.iter().take(x1).skip(x0) {
                        let a = u64::from(a);
                        alpha += a;
                        red += u64::from(r) * a;
                        green += u64::from(g) * a;
                        blue += u64::from(b) * a;
                    }
                }
                let n = ((y1 - y0) * (x1 - x0)) as u64;
                let mean = |sum: u64| sum.checked_div(alpha).unwrap_or(0) as u8;
                *out = [mean(red), mean(green), mean(blue), (alpha / n.max(1)) as u8];
            }
        }
        Self { width: w, height: h, rgba }
    }
}

/// The source pixels covered by destination pixel `i` of `dst`.
fn span(i: usize, dst: usize, src: usize) -> (usize, usize) {
    let lo = i * src / dst;
    (lo, ((i + 1) * src).div_ceil(dst).clamp(lo + 1, src))
}

/// Pixels of `p` (the bitmap's size) in the bitmap's format, colour scaled by `num / den`, the low `drop` bits of
/// every colour channel cleared (to make the stream smaller).
#[must_use]
pub fn encode(p: &Picture, format: Format, num: u32, den: u32, drop: u32) -> Vec<u8> {
    let mut out = Vec::with_capacity(p.width * p.height * format.bpp());
    for &[red, green, blue, alpha] in p.rgba.as_chunks::<4>().0 {
        let level = |v: u8| (u32::from(v) * num + den / 2) / den;
        match format {
            Format::Argb1555 => {
                let five = |v| ((level(v) * 31 + 127) / 255) >> drop.min(4) << drop.min(4);
                let v = u16::from(alpha >= 128) << 15 | (five(red) << 10 | five(green) << 5 | five(blue)) as u16;
                out.extend_from_slice(&v.to_le_bytes());
            }
            Format::Argb8888 => {
                let eight = |v| (level(v) >> drop.min(7) << drop.min(7)) as u8;
                out.extend_from_slice(&[eight(blue), eight(green), eight(red), alpha]);
            }
        }
    }
    out
}

/// A frame as 8-bit RGBA.
#[must_use]
pub fn decode(b: &Bitmap) -> Picture {
    let rgba = match b.format {
        Format::Argb1555 => b
            .data
            .as_chunks::<2>()
            .0
            .iter()
            .flat_map(|&p| {
                let v = u16::from_le_bytes(p);
                let c = |s: u16| (u32::from(v >> s & 31) * 255 / 31) as u8;
                [c(10), c(5), c(0), if v >> 15 == 1 { 255 } else { 0 }]
            })
            .collect(),
        Format::Argb8888 => b.data.as_chunks::<4>().0.iter().flat_map(|&[blue, g, r, a]| [r, g, blue, a]).collect(),
    };
    Picture { width: usize::from(b.width), height: usize::from(b.height), rgba }
}

/// Every frame of `stock` redrawn from `frames`: one picture is faded in over the stock frame count; as many pictures
/// as frames are used as they are. Sizes and formats stay those of `stock`.
///
/// # Errors
/// A picture count that is neither one nor the frame count.
pub fn replace_frames(stock: &Container, frames: &[Picture], drop: u32) -> Result<Container> {
    let n = stock.bitmaps.len();
    if frames.len() != 1 && frames.len() != n {
        return Err(Error::Picture(format!("give 1 picture or {n}, not {}", frames.len())));
    }
    let mut out = stock.clone();
    for (i, b) in out.bitmaps.iter_mut().enumerate() {
        let (source, num, den) = match frames {
            [one] => (one, i as u32 + 1, n as u32),
            _ => (frames.get(i).ok_or_else(|| Error::Picture("a frame is missing".into()))?, 1, 1),
        };
        let sized = source.fit(usize::from(b.width), usize::from(b.height));
        b.data = encode(&sized, b.format, num, den, drop);
    }
    Ok(out)
}

/// An original test card: a teal and amber checked square with a white ring and a diagonal stripe.
#[must_use]
pub fn test_card(size: usize) -> Picture {
    let mut rgba = Vec::with_capacity(size * size * 4);
    let s = size as i64;
    for y in 0..s {
        for x in 0..s {
            let (dx, dy) = (2 * x - s, 2 * y - s);
            let r2 = dx * dx + dy * dy;
            let ring = r2 <= (s * 7 / 10).pow(2) && r2 >= (s * 11 / 20).pow(2);
            let stripe = (x - y).abs() < s / 24;
            let check = (x * 6 / s + y * 6 / s) % 2 == 0;
            let c = if ring {
                [255, 255, 255]
            } else if stripe {
                [230, 40, 160]
            } else if check {
                [0, 150, 140]
            } else {
                [240, 170, 20]
            };
            rgba.extend_from_slice(&[c[0], c[1], c[2], 255]);
        }
    }
    Picture { width: size, height: size, rgba }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formats_round_trip_full_scale() {
        for format in [Format::Argb1555, Format::Argb8888] {
            let p = Picture { width: 2, height: 1, rgba: vec![255, 0, 255, 255, 0, 255, 0, 255] };
            let b = Bitmap { width: 2, height: 1, format, data: encode(&p, format, 1, 1, 0) };
            assert_eq!(decode(&b).rgba, p.rgba);
        }
    }

    #[test]
    fn fit_keeps_the_shape_and_fade_darkens() {
        let p = Picture { width: 4, height: 2, rgba: vec![200; 32] };
        let f = p.fit(4, 4);
        assert_eq!(f.rgba[3], 0);
        assert_eq!(f.rgba[16..20], [200, 200, 200, 200]);
        assert_eq!(encode(&p, Format::Argb8888, 1, 2, 0)[..4], [100, 100, 100, 200]);
    }
}
