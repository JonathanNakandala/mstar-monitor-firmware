//! Synthetic OSD resources built in memory (no vendor bytes), shared by the renderer tests.
#![allow(dead_code, clippy::unwrap_used, clippy::indexing_slicing)]

use emu_osd::res::Resources;

fn bitmaps() -> Vec<u8> {
    // 0810: header, a 2 x 2 ARGB1555 bitmap (red, transparent / transparent, blue), then two 1 x 1 (the first padded to 8 bytes)
    let mut d = vec![0u8; 0x42];
    d[..4].copy_from_slice(b"MST\0");
    let hsize = 0x42 + 15;
    d[4..8].copy_from_slice(&(hsize as u32).to_be_bytes());
    d[0x40..0x42].copy_from_slice(&3u16.to_be_bytes());
    d.extend_from_slice(&[0, 2, 0, 2, 0, 1, 0, 1, 0, 1, 0, 1, 1, 1, 1]);
    // pixels start at the header's end; the next bitmap starts at a multiple of 8 bytes (`DELL_ALIGN`)
    for v in [0x8000u16 | 31 << 10, 0, 0, 0x8000 | 31] {
        d.extend_from_slice(&v.to_le_bytes());
    }
    d.extend_from_slice(&(0x8000u16 | 31 << 5).to_le_bytes()); // bitmap 1: green, then 6 pad bytes of junk
    d.extend_from_slice(&[0xff; 6]);
    d.extend_from_slice(&0x8000u16.to_le_bytes()); // bitmap 2: black
    d
}

fn strings() -> Vec<u8> {
    // 0820: two languages of two strings; language 1 string 1 is an alias of language 0
    let mut d = vec![0u8; 64];
    d[..4].copy_from_slice(b"MST\0");
    let units = |s: &str| -> Vec<u8> { s.encode_utf16().chain([0]).flat_map(u16::to_le_bytes).collect() };
    let l0 = [units("H"), units("I")];
    let l1 = [units("I"), [8u16, 0].iter().flat_map(|u| u.to_le_bytes()).collect()];
    let tables = 68 + 8;
    let t_len = 4 + 4 * 3;
    let hsize = tables + 2 * t_len;
    d[4..8].copy_from_slice(&(hsize as u32).to_be_bytes());
    d.extend_from_slice(&2u32.to_be_bytes());
    d.extend_from_slice(&(tables as u32).to_be_bytes());
    d.extend_from_slice(&((tables + t_len) as u32).to_be_bytes());
    let mut body = Vec::new();
    for l in [&l0, &l1] {
        let mut offs = vec![body.len() as u32];
        for s in l {
            body.extend_from_slice(s);
            offs.push(body.len() as u32);
        }
        d.extend_from_slice(&2u32.to_be_bytes());
        for o in offs {
            d.extend_from_slice(&o.to_be_bytes());
        }
    }
    d.extend_from_slice(&body);
    d
}

fn font(glyphs: bool) -> Vec<u8> {
    let n = if glyphs { 2u32 } else { 0 };
    let mut d = vec![0u8; 0x80];
    let h = [
        0x466F_4E74,
        2,
        n,
        32,
        32,
        1,
        0,
        0x80,
        0x80 + 4 * n,
        u32::from(glyphs),
        256,
        0x80 + 4 * n + 6 * u32::from(glyphs),
        256 * n,
    ];
    for (i, v) in h.iter().enumerate() {
        d[4 * i..4 * i + 4].copy_from_slice(&v.to_le_bytes());
    }
    if glyphs {
        d.extend_from_slice(&[0, 5, 0, 1, 0, 6, 0, 1]); // ink boxes: advance 5 and 6
        for v in [0x48u16, 0x49, 0] {
            d.extend_from_slice(&v.to_le_bytes());
        }
        for g in 0..2 {
            let mut glyph = vec![0u8; 256];
            glyph[0] = 0b1100_0000; // row 0, pixel 0: full
            glyph[8 * 5] = 0b0100_0000 * u8::from(g == 1); // row 5, pixel 0: a third of full, glyph 1 only
            d.extend_from_slice(&glyph);
        }
    }
    d
}

pub(crate) fn resources() -> Resources {
    let (e, g) = (font(false), font(true));
    Resources::from_parts(&bitmaps(), &strings(), &[&e, &g, &e, &e, &e, &e]).unwrap()
}
