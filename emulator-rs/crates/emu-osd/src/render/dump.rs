//! Output of a framebuffer: an uncompressed PNG, an ASCII picture, and the SHA-256 digest of the RGBA bytes (the
//! equality check with the reference emulator). The files hold vendor art: write them only under a git-ignored folder.

use super::Canvas;
use sha2::{Digest, Sha256};

fn crc32(data: &[u8]) -> u32 {
    let mut c = 0xFFFF_FFFFu32;
    for &b in data {
        c ^= u32::from(b);
        for _ in 0..8 {
            c = if c & 1 != 0 { (c >> 1) ^ 0xEDB8_8320 } else { c >> 1 };
        }
    }
    !c
}

fn chunk(out: &mut Vec<u8>, kind: [u8; 4], data: &[u8]) {
    out.extend_from_slice(&(data.len() as u32).to_be_bytes());
    let mut body = kind.to_vec();
    body.extend_from_slice(data);
    out.extend_from_slice(&body);
    out.extend_from_slice(&crc32(&body).to_be_bytes());
}

/// An RGBA PNG (colour type 6, 8 bit) with stored (uncompressed) deflate blocks: no compressor needed, any viewer reads it.
#[must_use]
pub fn png(rgba: &[u8], w: usize, h: usize) -> Vec<u8> {
    let mut raw = Vec::with_capacity(h * (4 * w + 1));
    for row in rgba.chunks_exact(4 * w.max(1)).take(h) {
        raw.push(0);
        raw.extend_from_slice(row);
    }
    let mut z = vec![0x78, 0x01];
    let blocks: Vec<&[u8]> = raw.chunks(65_535).collect();
    for (i, b) in blocks.iter().enumerate() {
        z.push(u8::from(i + 1 == blocks.len()));
        z.extend_from_slice(&(b.len() as u16).to_le_bytes());
        z.extend_from_slice(&(!(b.len() as u16)).to_le_bytes());
        z.extend_from_slice(b);
    }
    if blocks.is_empty() {
        z.extend_from_slice(&[1, 0, 0, 0xFF, 0xFF]);
    }
    let (mut a, mut s) = (1u32, 0u32);
    for &b in &raw {
        a = (a + u32::from(b)) % 65_521;
        s = (s + a) % 65_521;
    }
    z.extend_from_slice(&((s << 16) | a).to_be_bytes());
    let mut out = b"\x89PNG\r\n\x1a\n".to_vec();
    let mut ihdr = (w as u32).to_be_bytes().to_vec();
    ihdr.extend_from_slice(&(h as u32).to_be_bytes());
    ihdr.extend_from_slice(&[8, 6, 0, 0, 0]);
    chunk(&mut out, *b"IHDR", &ihdr);
    chunk(&mut out, *b"IDAT", &z);
    chunk(&mut out, *b"IEND", &[]);
    out
}

/// The PNG of `area` (x0, y0, x1, y1) of the canvas, or of the box around everything drawn; an empty canvas gives a
/// 1 x 1 transparent image.
#[must_use]
pub fn canvas_png(c: &Canvas, area: Option<(usize, usize, usize, usize)>) -> Vec<u8> {
    match area.or_else(|| c.bounds()) {
        Some(r) => {
            let (px, w, h) = c.crop(r);
            png(&px, w, h)
        }
        None => png(&[0, 0, 0, 0], 1, 1),
    }
}

/// SHA-256 of the canvas RGBA bytes, lower-case hex.
#[must_use]
pub fn digest(c: &Canvas) -> String {
    crate::log::hex(&Sha256::digest(&c.buf))
}

/// An ASCII picture of `area` (default: the box around everything drawn), `cols` characters wide (cells are twice as tall
/// as wide); brightness picks the character, nothing drawn is a space.
#[must_use]
pub fn ascii(c: &Canvas, area: Option<(usize, usize, usize, usize)>, cols: usize) -> String {
    const RAMP: &[u8] = b".:-=+*#%@";
    let Some((x0, y0, x1, y1)) = area.or_else(|| c.bounds()) else { return String::new() };
    let (x1, y1) = (x1.min(c.w), y1.min(c.h));
    let w = x1 - x0;
    let cell_w = w.div_ceil(cols.max(1)).max(1);
    let cell_h = cell_w * 2;
    let mut out = String::new();
    for cy in (y0..y1).step_by(cell_h) {
        for cx in (x0..x1).step_by(cell_w) {
            let (mut sum, mut n, mut any) = (0u32, 0u32, false);
            for y in cy..(cy + cell_h).min(y1) {
                for x in cx..(cx + cell_w).min(x1) {
                    let o = 4 * (y * c.w + x);
                    if let Some(p) = c.buf.get(o..o + 4).filter(|p| p[3] != 0) {
                        sum += (299 * u32::from(p[0]) + 587 * u32::from(p[1]) + 114 * u32::from(p[2])) / 1000;
                        any = true;
                    }
                    n += 1;
                }
            }
            let ch = if any {
                RAMP.get((sum / n.max(1)) as usize * RAMP.len() / 256).copied().unwrap_or(b'@')
            } else {
                b' '
            };
            out.push(char::from(ch));
        }
        out.push('\n');
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_png_has_the_signature_and_the_checksums_of_known_data() {
        assert_eq!(crc32(b"123456789"), 0xCBF4_3926);
        let p = png(&[1, 2, 3, 255], 1, 1);
        assert_eq!(&p[..8], b"\x89PNG\r\n\x1a\n");
        assert!(p.ends_with(&[0xAE, 0x42, 0x60, 0x82]));
    }
}
