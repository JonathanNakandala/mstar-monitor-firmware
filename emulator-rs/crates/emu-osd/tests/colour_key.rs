//! The GOP colour key: the OSD plane's key colour is ARGB1555 0x0420 (5-bit R 1, G 1, B 0; 8, 8, 0 widened), so a pixel of
//! that colour is transparent in the picture, also when it is drawn over other content (the shortcut bar window 2: a 350 x 67
//! fill at its unmoved position, in the key colour). `set_raw_key` shows it as a colour. Synthetic, no vendor bytes.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_osd::log::{Draw, Entry};
use emu_osd::render::Renderer;

mod common;
use common::resources as res;

fn fill(rect: [i32; 4], argb: u32) -> Entry {
    Entry::Draw(Draw { kind: 2, rect, rec: argb.to_le_bytes().to_vec(), dc: 0, tick: 0, text: None })
}

fn geom(hwnd: u32, rect: [i32; 4]) -> Entry {
    Entry::Geom { hwnd, parent: 0, rect }
}

fn show(hwnd: u32) -> Entry {
    Entry::Show { hwnd, on: 1, tick: 0, last: None }
}

fn px(r: &Renderer, x: usize, y: usize) -> [u8; 4] {
    let o = 4 * (y * r.canvas.w + x);
    r.canvas.buf[o..o + 4].try_into().unwrap()
}

const KEY_FILL: u32 = 0xff08_0800;
const RED: [u8; 4] = [255, 0, 0, 255];

#[test]
fn a_pixel_of_the_key_colour_is_transparent() {
    let res = res();
    let mut r = Renderer::new(&res, 32, 32, 0);
    // the stock fill, a fill whose 5-bit channels are the key's too (0x0f, 0x0f, 0x07 widen alike), a near miss, and a plain colour
    r.play(
        &[
            fill([0, 0, 4, 4], KEY_FILL),
            fill([4, 0, 4, 4], 0xff0f_0f07),
            fill([8, 0, 4, 4], 0xff10_0800),
            fill([12, 0, 4, 4], 0xffff_0000),
        ],
        &mut |_, _, _| {},
    );
    assert_eq!((px(&r, 1, 1), px(&r, 5, 1)), ([0; 4], [0; 4]));
    assert_eq!(px(&r, 9, 1), [0x10, 8, 0, 255], "R 2 is not the key");
    assert_eq!(px(&r, 13, 1), RED);
}

#[test]
fn a_key_pixel_erases_what_is_under_it_and_raw_key_shows_the_colour() {
    let res = res();
    let entries = [
        fill([0, 0, 8, 8], 0xffff_0000),
        geom(7, [2, 2, 4, 4]),
        show(7),
        fill([2, 2, 4, 4], KEY_FILL), // a window's own background over the red base fill
    ];
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.play(&entries, &mut |_, _, _| {});
    assert_eq!(
        (px(&r, 0, 0), px(&r, 3, 3), px(&r, 7, 7)),
        (RED, [0; 4], RED),
        "the framebuffer pixel is replaced by the key"
    );
    let mut raw = Renderer::new(&res, 16, 16, 0);
    raw.set_raw_key(true);
    raw.play(&entries, &mut |_, _, _| {});
    assert_eq!(px(&raw, 3, 3), [8, 8, 0, 255]);
    raw.reset();
    raw.play(&entries[..1], &mut |_, _, _| {});
    raw.play(&entries[1..], &mut |_, _, _| {});
    assert_eq!(px(&raw, 3, 3), [8, 8, 0, 255], "reset keeps the view choice");
}

#[test]
fn an_unmoved_window_filled_with_the_key_shows_no_rectangle() {
    let res = res();
    let mut r = Renderer::new(&res, 32, 32, 0);
    r.play(
        &[geom(2, [0, 0, 8, 8]), show(2), fill([0, 0, 8, 8], KEY_FILL), fill([10, 10, 4, 4], 0xff00_ff00)],
        &mut |_, _, _| {},
    );
    assert_eq!((px(&r, 3, 3), px(&r, 11, 11)), ([0; 4], [0, 255, 0, 255]));
}
