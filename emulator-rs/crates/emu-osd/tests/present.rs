//! Tests on synthetic logs (no vendor bytes): with the firmware's copy step only presented rectangles reach the
//! picture, the closed-OSD states come from the map, and a stored log without `present` entries renders as before.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_osd::OsdMap;
use emu_osd::log::{Draw, Entry};
use emu_osd::render::Renderer;

mod common;
use common::resources;

fn fill(rect: [i32; 4], argb: u32) -> Entry {
    Entry::Draw(Draw { kind: 2, rect, rec: argb.to_le_bytes().to_vec(), dc: 0, tick: 0, text: None })
}

fn present(rect: [i32; 4]) -> Entry {
    Entry::Present { rect, tick: 0 }
}

fn mark(ui: u32) -> Entry {
    Entry::Mark { label: "ui".into(), tick: 0, ui: Some(ui) }
}

fn alpha(r: &Renderer, x: usize, y: usize) -> u8 {
    r.canvas.buf[4 * (y * r.canvas.w + x) + 3]
}

const RED: u32 = 0xffff_0000;

#[test]
fn only_presented_rectangles_reach_the_picture() {
    let res = resources();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.for_map(&map);
    r.play(&[fill([0, 0, 4, 4], RED), fill([8, 8, 4, 4], RED)], &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 0, "drawn, not copied yet");
    r.play(&[present([0, 0, 6, 6]), present([-4, 14, 100, 100])], &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 255);
    assert_eq!(alpha(&r, 9, 9), 0, "outside every presented rectangle");
    assert_eq!(r.stats.kinds, [(2, 2, 2)]);
}

#[test]
fn a_show_or_move_entry_is_not_used_with_the_copy_step_and_the_key_colour_is_transparent() {
    let res = resources();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.for_map(&map);
    let entries = [
        Entry::Geom { hwnd: 2, parent: 0, rect: [0, 0, 4, 4] },
        Entry::Show { hwnd: 2, on: 1, tick: 0, last: None },
        Entry::Move { hwnd: 2, x: 8, y: 8, tick: 0 },
        fill([0, 0, 4, 4], RED),
        fill([4, 0, 4, 4], 0xff08_0800),
        present([0, 0, 8, 4]),
    ];
    r.play(&entries, &mut |_, _, _| {});
    assert_eq!((alpha(&r, 1, 1), alpha(&r, 5, 1)), (255, 0));
}

#[test]
fn a_closed_osd_clears_the_picture_and_not_the_back_buffer() {
    let res = resources();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.for_map(&map);
    r.play(&[fill([0, 0, 4, 4], RED), present([0, 0, 4, 4]), mark(0x10)], &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 0);
    r.play(&[present([0, 0, 4, 4])], &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 255, "the firmware's buffer still holds it");
    r.reset();
    r.play(&[fill([0, 0, 4, 4], RED)], &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 0, "reset keeps the copy step");
}

#[test]
fn the_up3218k_closed_states_come_from_its_map_so_the_main_menu_stays() {
    let res = resources();
    let map = OsdMap::embedded_up3218k("dell-up3218k").unwrap();
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.for_map(&map);
    r.play(&[fill([0, 0, 4, 4], RED), present([0, 0, 4, 4]), mark(0x10)], &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 255, "0x10 is the UP3218K's main menu");
    for idle in [9, 2] {
        r.play(&[present([0, 0, 4, 4]), mark(idle)], &mut |_, _, _| {});
        assert_eq!(alpha(&r, 1, 1), 0, "{idle} is closed");
    }
}

#[test]
fn a_stored_log_without_present_entries_keeps_the_old_path() {
    let res = resources();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let old = [fill([0, 0, 4, 4], RED)];
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.for_log(&map, &old);
    r.play(&old, &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 255);
    let new = [fill([0, 0, 4, 4], RED), present([8, 8, 1, 1])];
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.for_log(&map, &new);
    r.play(&new, &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 0);
}

#[test]
fn a_buffer_fill_erases_a_closed_popup_and_a_fill_of_a_shown_buffer_acts_at_once() {
    let res = resources();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.for_map(&map);
    let clear = |buffer, argb, rect| Entry::Clear { buffer, argb, rect, tick: 0 };
    r.play(&[fill([0, 0, 4, 4], RED), present([0, 0, 16, 16])], &mut |_, _, _| {});
    r.play(&[clear(0, 0xff08_0800, [0, 0, 2, 4])], &mut |_, _, _| {});
    assert_eq!(alpha(&r, 1, 1), 255, "the off-screen buffer only");
    r.play(&[present([0, 0, 16, 16])], &mut |_, _, _| {});
    assert_eq!((alpha(&r, 1, 1), alpha(&r, 3, 1)), (0, 255), "the key colour copies as transparent");
    r.play(&[clear(2, 0x0008_0800, [0, 0, 16, 16])], &mut |_, _, _| {});
    assert_eq!(alpha(&r, 3, 1), 0, "a displayed buffer");
}
