//! A std-only PNG writer (8-bit grey and RGB) and reader (8-bit grey, grey+alpha, RGB, RGBA; no interlace).

use crate::deflate::{FormatError, zlib_compress, zlib_decompress};

const SIGNATURE: [u8; 8] = [0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A];

/// CRC-32 (the PNG polynomial).
#[must_use]
pub fn crc32(data: &[u8]) -> u32 {
    let mut table = [0_u32; 256];
    for (n, t) in table.iter_mut().enumerate() {
        let mut c = n as u32;
        for _ in 0..8 {
            c = if c & 1 == 1 { 0xEDB8_8320 ^ (c >> 1) } else { c >> 1 };
        }
        *t = c;
    }
    !data.iter().fold(!0_u32, |c, &b| table[usize::from((c as u8) ^ b)] ^ (c >> 8))
}

/// A decoded 8-bit picture.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Image {
    /// Width in pixels.
    pub width: usize,
    /// Height in pixels.
    pub height: usize,
    /// Samples per pixel: 1 grey, 2 grey+alpha, 3 RGB, 4 RGBA.
    pub channels: usize,
    /// Row-major samples.
    pub data: Vec<u8>,
}

fn chunk(out: &mut Vec<u8>, kind: [u8; 4], body: &[u8]) {
    out.extend_from_slice(&(body.len() as u32).to_be_bytes());
    let start = out.len();
    out.extend_from_slice(&kind);
    out.extend_from_slice(body);
    let crc = crc32(out.get(start..).unwrap_or(&[]));
    out.extend_from_slice(&crc.to_be_bytes());
}

fn paeth(a: u8, b: u8, c: u8) -> u8 {
    let (ia, ib, ic) = (i32::from(a), i32::from(b), i32::from(c));
    let p = ia + ib - ic;
    let (pa, pb, pc) = ((p - ia).abs(), (p - ib).abs(), (p - ic).abs());
    if pa <= pb && pa <= pc {
        a
    } else if pb <= pc {
        b
    } else {
        c
    }
}

/// Filter one row with filter type `t` (0 none, 1 sub, 2 up, 4 paeth).
fn filter_row(t: u8, row: &[u8], prev: &[u8], bpp: usize) -> Vec<u8> {
    (0..row.len())
        .map(|i| {
            let a = if i >= bpp { row[i - bpp] } else { 0 };
            let (b, c) = (prev[i], if i >= bpp { prev[i - bpp] } else { 0 });
            row[i].wrapping_sub(match t {
                1 => a,
                2 => b,
                4 => paeth(a, b, c),
                _ => 0,
            })
        })
        .collect()
}

/// Encode an 8-bit picture: `channels` 1 (grey) or 3 (RGB). Returns `None` for a size mismatch or other channels.
#[must_use]
pub fn encode(width: usize, height: usize, channels: usize, data: &[u8]) -> Option<Vec<u8>> {
    let colour = match channels {
        1 => 0_u8,
        3 => 2,
        _ => return None,
    };
    let stride = width * channels;
    if data.len() != stride * height || width == 0 || height == 0 {
        return None;
    }
    let mut raw = Vec::with_capacity((stride + 1) * height);
    let zero = vec![0_u8; stride];
    for (y, row) in data.chunks(stride).enumerate() {
        let prev = if y == 0 { &zero[..] } else { &data[(y - 1) * stride..y * stride] };
        let best = [0_u8, 1, 2, 4]
            .iter()
            .map(|&t| (t, filter_row(t, row, prev, channels)))
            .min_by_key(|(_, f)| f.iter().map(|&b| u64::from(b.min(255 - b))).sum::<u64>())?;
        raw.push(best.0);
        raw.extend_from_slice(&best.1);
    }
    let mut out = SIGNATURE.to_vec();
    let mut head = Vec::new();
    head.extend_from_slice(&(width as u32).to_be_bytes());
    head.extend_from_slice(&(height as u32).to_be_bytes());
    head.extend_from_slice(&[8, colour, 0, 0, 0]);
    chunk(&mut out, *b"IHDR", &head);
    chunk(&mut out, *b"IDAT", &zlib_compress(&raw));
    chunk(&mut out, *b"IEND", &[]);
    Some(out)
}

/// Decode an 8-bit, non-interlaced PNG; chunk CRCs and the zlib checksum are checked.
///
/// # Errors
/// On a malformed or unsupported file.
pub fn decode(bytes: &[u8]) -> Result<Image, FormatError> {
    if bytes.get(..8) != Some(&SIGNATURE[..]) {
        return Err(FormatError("not a PNG"));
    }
    let (mut pos, mut header, mut idat) = (8, None, Vec::new());
    while let Some(head) = bytes.get(pos..pos + 8) {
        let len = u32::from_be_bytes([head[0], head[1], head[2], head[3]]) as usize;
        let body = bytes.get(pos + 8..pos + 8 + len).ok_or(FormatError("chunk past end"))?;
        let crc = bytes.get(pos + 8 + len..pos + 12 + len).ok_or(FormatError("chunk past end"))?;
        if crc != crc32(&bytes[pos + 4..pos + 8 + len]).to_be_bytes() {
            return Err(FormatError("chunk CRC mismatch"));
        }
        match &head[4..8] {
            b"IHDR" => header = Some(body.to_vec()),
            b"IDAT" => idat.extend_from_slice(body),
            b"IEND" => break,
            _ => {}
        }
        pos += 12 + len;
    }
    let hd = header.filter(|h| h.len() == 13).ok_or(FormatError("missing IHDR"))?;
    let (width, height) = (
        u32::from_be_bytes([hd[0], hd[1], hd[2], hd[3]]) as usize,
        u32::from_be_bytes([hd[4], hd[5], hd[6], hd[7]]) as usize,
    );
    let channels = match (hd[8], hd[9], hd[12]) {
        (8, 0, 0) => 1,
        (8, 4, 0) => 2,
        (8, 2, 0) => 3,
        (8, 6, 0) => 4,
        _ => return Err(FormatError("only 8-bit non-interlaced grey, grey+alpha, RGB and RGBA")),
    };
    let raw = zlib_decompress(&idat)?;
    let stride = width * channels;
    if raw.len() != (stride + 1) * height {
        return Err(FormatError("pixel data size"));
    }
    let mut data = vec![0_u8; stride * height];
    for (y, line) in raw.chunks(stride + 1).enumerate() {
        let (kind, row) = (line[0], &line[1..]);
        for i in 0..stride {
            let left = if i >= channels { data[y * stride + i - channels] } else { 0 };
            let up = if y > 0 { data[(y - 1) * stride + i] } else { 0 };
            let corner = if y > 0 && i >= channels { data[(y - 1) * stride + i - channels] } else { 0 };
            let add = match kind {
                0 => 0,
                1 => left,
                2 => up,
                3 => u8::midpoint(left, up),
                4 => paeth(left, up, corner),
                _ => return Err(FormatError("bad filter type")),
            };
            data[y * stride + i] = row[i].wrapping_add(add);
        }
    }
    Ok(Image { width, height, channels, data })
}
