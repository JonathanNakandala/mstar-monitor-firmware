//! `ShowWindow` and `MoveWindow` entries in the renderer: a window keeps its content and moves with it, windows stay over
//! the base layer, a hide takes the descendants with it, and a window shown again is back unrepainted. Synthetic, no vendor bytes.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_osd::log::{Draw, Entry};
use emu_osd::render::Renderer;
use emu_osd::res::Resources;

mod common;
use common::resources as res;

fn fill(rect: [i32; 4], argb: u32) -> Entry {
    Entry::Draw(Draw { kind: 2, rect, rec: argb.to_le_bytes().to_vec(), dc: 0, tick: 0, text: None })
}

fn show(hwnd: u32, on: u32, last: Option<u32>) -> Entry {
    Entry::Show { hwnd, on, tick: 0, last }
}

fn mv(hwnd: u32, x: i32, y: i32) -> Entry {
    Entry::Move { hwnd, x, y, tick: 0 }
}

fn px(r: &Renderer, x: usize, y: usize) -> [u8; 4] {
    let o = 4 * (y * r.canvas.w + x);
    r.canvas.buf[o..o + 4].try_into().unwrap()
}

const RED: [u8; 4] = [255, 0, 0, 255];
const GREEN: [u8; 4] = [0, 255, 0, 255];
const GREY: [u8; 4] = [0x84, 0x84, 0x84, 255];

fn renderer(res: &Resources) -> Renderer<'_> {
    Renderer::new(res, 64, 64, 0)
}

#[test]
fn a_move_relocates_the_content_and_a_window_stays_over_the_base() {
    let res = res();
    let mut r = renderer(&res);
    r.play(&[show(5, 1, None), mv(5, 10, 10), fill([10, 10, 6, 4], 0xffff_0000)], &mut |_, _, _| {});
    assert_eq!((px(&r, 10, 10), px(&r, 15, 13)), (RED, RED));
    r.play(&[mv(5, 30, 30)], &mut |_, _, _| {});
    assert_eq!((px(&r, 10, 10), px(&r, 30, 30), px(&r, 35, 33)), ([0; 4], RED, RED), "content went with the window");
    assert_eq!(px(&r, 36, 30), [0; 4]);
    // a later fill of the base layer over the whole canvas does not cover the window
    r.play(&[fill([0, 0, 64, 64], 0xff80_8080)], &mut |_, _, _| {});
    assert_eq!((px(&r, 0, 0), px(&r, 30, 30)), (GREY, RED));
}

#[test]
fn a_hide_takes_the_descendants_and_a_show_brings_the_content_back_unrepainted() {
    let res = res();
    let mut r = renderer(&res);
    r.play(
        &[
            show(5, 1, None),
            show(6, 1, None),
            mv(5, 2, 2),
            mv(6, 20, 20),
            fill([2, 2, 4, 4], 0xffff_0000),
            fill([20, 20, 4, 4], 0xff00_ff00),
            fill([0, 40, 64, 4], 0xff80_8080),
        ],
        &mut |_, _, _| {},
    );
    assert_eq!((px(&r, 2, 2), px(&r, 20, 20)), (RED, GREEN));
    r.play(&[show(5, 0, Some(6))], &mut |_, _, _| {});
    assert_eq!((px(&r, 2, 2), px(&r, 20, 20), px(&r, 0, 40)), ([0; 4], [0; 4], GREY), "both hidden, base stays");
    r.play(&[show(6, 1, None)], &mut |_, _, _| {});
    assert_eq!((px(&r, 2, 2), px(&r, 20, 20)), ([0; 4], GREEN), "only the one shown again, with its old content");
}

#[test]
fn an_idle_mark_hides_every_window() {
    let res = res();
    let mut r = renderer(&res);
    let mut seen = 0;
    r.play(
        &[
            show(5, 1, None),
            mv(5, 1, 1),
            fill([1, 1, 3, 3], 0xffff_0000),
            Entry::Mark { label: "idle".into(), tick: 0, ui: Some(0x10) },
        ],
        &mut |_, _, c| seen = c.buf.chunks(4).filter(|p| p[3] != 0).count(),
    );
    assert_eq!(seen, 9, "the mark sees the window");
    assert_eq!(px(&r, 1, 1), [0; 4], "and then the picture is closed");
}
