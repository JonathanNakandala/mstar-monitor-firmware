//! Synthetic register sets (no firmware data).

use super::{BASE, Format, Gop};

const WIN0: u32 = 0x200;
const GOP1: u32 = 0x600;

fn set(g: &mut Gop, bank_offset: u32, reg: u32, value: u32) {
    g.note(BASE + bank_offset + 4 * reg, 2, value);
}

/// A 4x2 window of `format` at `base` on GOP `n`, key colour 0x080800 on.
fn window(g: &mut Gop, n: u32, format: u32, base: u32) {
    let main = n * GOP1;
    set(g, main, 0x00, 0x0800);
    set(g, main, 0x24, 0x0800);
    set(g, main, 0x25, 0x0008);
    // The plane is 8x8: the width register counts pairs of pixels.
    set(g, main, 0x30, 4);
    set(g, main, 0x31, 8);
    set(g, main + WIN0, 0x00, 0x4001 | format << 4);
    set(g, main + WIN0, 0x01, base & 0xffff);
    set(g, main + WIN0, 0x02, base >> 16);
    set(g, main + WIN0, 0x05, 4);
    set(g, main + WIN0, 0x08, 2);
    set(g, main + WIN0, 0x09, 8);
}

/// DRAM whose 16-bit pixel at index i is `pixel(i)`.
fn dram(pixel: impl Fn(u32) -> u16) -> impl FnMut(u32, usize) -> Option<Vec<u8>> {
    move |at, len| Some((0..len as u32 / 2).flat_map(|i| pixel((at - 0x1000) / 2 + i).to_le_bytes()).collect())
}

#[test]
fn no_window_is_an_empty_screen() {
    let g = Gop::default();
    assert!(g.layers().is_empty());
    assert_eq!(g.screen(|_, _| None).rgba.len(), 0);
}

#[test]
fn window_position_key_and_alpha() {
    let mut g = Gop::default();
    window(&mut g, 0, 6, 0x1000);
    set(&mut g, 0, 0x32, 1);
    set(&mut g, 0, 0x34, 3);
    set(&mut g, WIN0, 0x0A, 0x80);
    let layer = g.layers().remove(0).unwrap();
    // The horizontal position counts four pixels a step, the vertical one lines.
    assert_eq!((layer.format, layer.at, layer.size, layer.key), (Format::Argb1555, (4, 3), (4, 2), Some(0x0008_0800)));
    // Pixel 0 is the key colour (opaque bit set), pixel 1 red, pixel 2 red with the alpha bit clear.
    let s = g.screen(dram(|i| match i {
        0 => 0x8420,
        1 => 0xfc00,
        _ => 0x7c00,
    }));
    assert_eq!((s.width, s.height), (8, 8));
    let at = |x: usize, y: usize| &s.rgba[(y * 8 + x) * 4..][..4];
    assert_eq!(at(4, 3), [0, 0, 0, 0]);
    assert_eq!(at(5, 3), [255, 0, 0, 0x80]);
    assert_eq!(at(6, 3), [0, 0, 0, 0]);
}

#[test]
fn stretch_ratio_doubles() {
    let mut g = Gop::default();
    window(&mut g, 0, 6, 0x1000);
    set(&mut g, 0, 0x35, 0x800);
    set(&mut g, 0, 0x36, 0x800);
    let s = g.screen(dram(|i| if i == 1 { 0xfc00 } else { 0 }));
    let red: Vec<usize> = s.rgba.chunks(4).enumerate().filter(|(_, p)| p[3] != 0).map(|(i, _)| i).collect();
    assert_eq!(red, [2, 3, 10, 11]);
}

#[test]
fn second_gop_on_the_same_buffer_is_placed_at_its_offset() {
    let mut g = Gop::default();
    window(&mut g, 0, 6, 0x1000);
    window(&mut g, 1, 6, 0x1000);
    // Eight bytes: column 4.
    set(&mut g, GOP1 + WIN0, 0x0C, 8);
    let layers: Vec<_> = g.layers().into_iter().map(Result::unwrap).collect();
    assert_eq!((layers[1].src, layers[1].at), ((4, 0), (4, 0)));
    assert_eq!(g.screen(dram(|_| 0xfc00)).width, 8);
}

#[test]
fn palette_entry_is_stored_on_the_write_strobe() {
    let mut g = Gop::default();
    set(&mut g, 0, 0x03, 0x2233);
    set(&mut g, 0, 0x04, 0xff11);
    set(&mut g, 0, 0x05, 7);
    assert_eq!(g.palette(0).unwrap()[7], 0);
    set(&mut g, 0, 0x05, 0x107);
    assert_eq!(g.palette(0).unwrap()[7], 0xff11_2233);
}

#[test]
fn a_buffer_nobody_wrote_is_not_a_picture() {
    let mut g = Gop::default();
    window(&mut g, 0, 6, 0x1000);
    let (s, blank) = g.screen_without_fill(dram(|_| 0x5a5a), 0x5a);
    assert_eq!(blank, [0x1000]);
    assert!(s.rgba.iter().all(|b| *b == 0));
    assert!(g.screen_without_fill(dram(|i| if i == 1 { 0xfc00 } else { 0x5a5a }), 0x5a).1.is_empty());
}

#[test]
fn unknown_format_is_reported() {
    let mut g = Gop::default();
    window(&mut g, 0, 13, 0x1000);
    assert!(g.layers().remove(0).unwrap_err().contains("format 13"));
}
