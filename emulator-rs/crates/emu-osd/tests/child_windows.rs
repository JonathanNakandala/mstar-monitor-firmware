//! Position records in the renderer: a window with a record has its size and its own surface, a child follows a moved
//! parent, a parent's repaint does not wipe a child (a row icon), a draw goes to the window whose rectangle it is, and a show
//! reaches the ids up to `last`. Synthetic, no vendor bytes.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_osd::log::{Draw, Entry};
use emu_osd::render::Renderer;

mod common;
use common::resources as res;

fn fill(rect: [i32; 4], argb: u32) -> Entry {
    Entry::Draw(Draw { kind: 2, rect, rec: argb.to_le_bytes().to_vec(), dc: 0, tick: 0, text: None })
}

fn bitmap(rect: [i32; 4]) -> Entry {
    Entry::Draw(Draw { kind: 4, rect, rec: vec![0, 0, 0, 0], dc: 0, tick: 0, text: None })
}

fn geom(hwnd: u32, parent: u32, rect: [i32; 4]) -> Entry {
    Entry::Geom { hwnd, parent, rect }
}

fn show(hwnd: u32, on: u32, last: Option<u32>) -> Entry {
    Entry::Show { hwnd, on, tick: 0, last }
}

fn px(r: &Renderer, x: usize, y: usize) -> [u8; 4] {
    let o = 4 * (y * r.canvas.w + x);
    r.canvas.buf[o..o + 4].try_into().unwrap()
}

const RED: [u8; 4] = [255, 0, 0, 255];
const BLUE: [u8; 4] = [0, 0, 255, 255];
const GREY: [u8; 4] = [0x84, 0x84, 0x84, 255];

/// A row (window 2, record (4, 20, 40, 12), child 3 an icon at (6, 22) of 2 x 2) shown with its range, then moved by `dy`.
fn row(dy: i32) -> Vec<Entry> {
    vec![
        geom(2, 1, [4, 20, 40, 12]),
        geom(3, 2, [6, 22, 2, 2]),
        show(2, 1, Some(3)),
        Entry::Move { hwnd: 2, x: 4, y: 20 + dy, tick: 0 },
    ]
}

#[test]
fn a_child_survives_its_parents_repaint_and_follows_its_move() {
    let res = res();
    let mut r = Renderer::new(&res, 64, 64, 0);
    let mut log = row(0);
    // row background first, then the icon (the synthetic bitmap 0 is 2 x 2: red, clear / clear, blue)
    log.extend([fill([4, 20, 40, 12], 0xff80_8080), bitmap([6, 22, 2, 2])]);
    r.play(&log, &mut |_, _, _| {});
    assert_eq!((px(&r, 6, 22), px(&r, 7, 23), px(&r, 10, 30)), (RED, BLUE, GREY));
    // the row repaints its background: the icon window keeps its pixels
    r.play(&[fill([4, 20, 40, 12], 0xff80_8080)], &mut |_, _, _| {});
    assert_eq!((px(&r, 6, 22), px(&r, 7, 23)), (RED, BLUE), "icon not wiped");
    // the row moves 10 down, the icon (never moved itself) goes with it
    r.play(&[Entry::Move { hwnd: 2, x: 4, y: 30, tick: 0 }], &mut |_, _, _| {});
    assert_eq!((px(&r, 6, 22), px(&r, 6, 32), px(&r, 7, 33), px(&r, 10, 40)), ([0; 4], RED, BLUE, GREY));
}

#[test]
fn a_hide_with_the_range_takes_the_child_and_a_show_with_the_range_brings_it_back() {
    let res = res();
    let mut r = Renderer::new(&res, 64, 64, 0);
    let mut log = row(0);
    log.extend([fill([4, 20, 40, 12], 0xff80_8080), bitmap([6, 22, 2, 2])]);
    log.push(show(2, 0, Some(3)));
    r.play(&log, &mut |_, _, _| {});
    assert_eq!((px(&r, 6, 22), px(&r, 10, 30)), ([0; 4], [0; 4]));
    r.play(&[show(2, 1, Some(3))], &mut |_, _, _| {});
    assert_eq!((px(&r, 6, 22), px(&r, 10, 30)), (RED, GREY));
}

#[test]
fn a_draw_goes_to_the_window_of_its_rectangle_not_to_a_small_window_at_its_origin() {
    let res = res();
    let mut r = Renderer::new(&res, 64, 64, 0);
    // window 4 is a 40 x 1 line at the origin of window 5, a 40 x 8 panel: the panel fill must not be clipped to the line
    let log = [
        geom(4, 0, [0, 0, 40, 1]),
        geom(5, 0, [0, 0, 40, 8]),
        show(4, 1, None),
        show(5, 1, None),
        fill([0, 0, 40, 8], 0xffff_0000),
    ];
    r.play(&log, &mut |_, _, _| {});
    assert_eq!((px(&r, 0, 0), px(&r, 39, 7), px(&r, 40, 7)), (RED, RED, [0; 4]));
}

#[test]
fn a_window_whose_record_changes_size_gets_a_new_surface() {
    let res = res();
    let mut r = Renderer::new(&res, 64, 64, 0);
    r.play(&[geom(2, 0, [0, 0, 4, 4]), show(2, 1, None), fill([0, 0, 4, 4], 0xffff_0000)], &mut |_, _, _| {});
    assert_eq!(px(&r, 3, 3), RED);
    r.play(&[geom(2, 0, [0, 0, 8, 8])], &mut |_, _, _| {});
    assert_eq!(px(&r, 3, 3), [0; 4], "a new page's window of the same id starts blank");
}

/// A window whose parent was never logged (the Dell Display Info page, window 734 of parent 347: a record is logged only for the
/// window that is shown and its descendants) is in the tree of the moved root, so its block-relative record is at the root's position
/// plus the record; a window of parent 0 (the screen) stays where its record says. Before: the page sat at (6, 4) and a stale window under
/// it showed through.
#[test]
fn a_window_of_a_never_logged_parent_sits_at_the_root_origin_plus_its_record() {
    let res = res();
    let mut r = Renderer::new(&res, 64, 64, 0);
    let log = vec![
        Entry::Move { hwnd: 1, x: 10, y: 10, tick: 0 },
        geom(5, 99, [6, 4, 20, 10]),
        geom(7, 0, [2, 2, 6, 6]),
        show(5, 1, None),
        show(7, 1, None),
        fill([16, 14, 20, 10], 0xff80_8080),
        fill([2, 2, 6, 6], 0xffff_0000),
    ];
    r.play(&log, &mut |_, _, _| {});
    assert_eq!((px(&r, 16, 14), px(&r, 35, 23), px(&r, 36, 23)), (GREY, GREY, [0; 4]), "page at root + record");
    assert_eq!(
        (px(&r, 20, 6), px(&r, 2, 2), px(&r, 7, 7)),
        ([0; 4], RED, RED),
        "nothing at the raw record; screen window unmoved"
    );
}
