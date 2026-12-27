//! The ink-box row store of the Samsung G5 fonts. These partitions are released-12-22-5 only for
//! what passes a structure check, so the parse is that check: tables back to back from 0x80 to the exact end of the data, a
//! store of exactly the rows of the ink boxes, and no stored pixel outside its glyph's box. Anything else is refused.
//! The glyphs come out as full cells with the ink moved to the left edge, so the pen advances by the ink width [I].

use super::fonts::Font;

fn le16(d: &[u8], at: usize) -> Option<u16> {
    Some(u16::from_le_bytes(d.get(at..at + 2)?.try_into().ok()?))
}

/// Row `bits` (big endian, `rb` bytes) as a number; rows here are at most 16 bytes.
fn row(bytes: &[u8]) -> u128 {
    bytes.iter().fold(0, |v, b| (v << 8) | u128::from(*b))
}

pub(super) fn parse(d: &[u8], h: &[usize]) -> Result<Font, String> {
    let fail = |m: &str| Err(format!("font: {m}: refused"));
    let &[_, bpp, n, width, height, pitch, _, bb, cm, nblk, _, at, total] = h else { return fail("short header") };
    if !matches!(bpp, 1 | 2 | 4) || pitch != 1 || width == 0 || height == 0 || width > 128 || height > 128 || n > 0xffff
    {
        return fail("header values outside a font's ranges");
    }
    let rb = width.div_ceil(8) * bpp;
    if rb > 16 || nblk > 0xffff || bb != 0x80 || cm != bb + 4 * n || at != cm + 6 * nblk || at + total != d.len() {
        return fail("tables are not back to back to the end of the data");
    }
    let mut blocks = Vec::with_capacity(nblk);
    let mut last = 0u16;
    for k in 0..nblk {
        let b = cm + 6 * k;
        let (Some(a), Some(z), Some(i)) = (le16(d, b), le16(d, b + 2), le16(d, b + 4)) else { return fail("blocks") };
        if a <= last || a > z || usize::from(i) + usize::from(z - a) >= n {
            return fail("code blocks out of order or past the glyph count");
        }
        last = z;
        blocks.push((a, z, i));
    }
    let Some(boxes) = d.get(bb..cm) else { return fail("boxes") };
    let boxes: Vec<[u8; 4]> = boxes.chunks_exact(4).filter_map(|b| <[u8; 4]>::try_from(b).ok()).collect();
    let fits =
        |b: &[u8; 4]| usize::from(b[0]) + usize::from(b[1]) <= width && usize::from(b[2]) + usize::from(b[3]) <= height;
    if !boxes.iter().all(fits) || total != rb * boxes.iter().map(|b| usize::from(b[3])).sum::<usize>() {
        return fail("the glyph store does not follow from the ink boxes");
    }
    let mut glyphs = Vec::with_capacity(n);
    let mut rest = d.get(at..).unwrap_or_default();
    for b in &boxes {
        let [x0, w, y0, rows] = b.map(usize::from);
        let inside = if w == 0 { 0 } else { (u128::MAX >> (128 - w * bpp)) << (rb * 8 - (x0 + w) * bpp) };
        let mut cell = vec![0u8; rb * height];
        for (y, out) in cell.chunks_exact_mut(rb).skip(y0).take(rows).enumerate() {
            let Some(src) = rest.get(y * rb..(y + 1) * rb) else { return fail("a glyph runs past the data") };
            let v = row(src);
            if v & !inside != 0 {
                return fail("pixels outside an ink box");
            }
            let moved = (v << (x0 * bpp)).to_be_bytes();
            out.copy_from_slice(moved.get(16 - rb..).unwrap_or_default());
        }
        rest = rest.get(rows * rb..).unwrap_or_default();
        glyphs.push(cell);
    }
    let boxes = boxes.into_iter().map(|b| [0, b[1], b[2], b[3]]).collect();
    Ok(Font::from_cells((bpp, width, height, pitch), boxes, blocks, glyphs))
}
