//! The renderer on synthetic resources built in memory (no vendor bytes): always runs.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_osd::log::{Draw, Entry};
use emu_osd::render::{Renderer, dump};
use emu_osd::res::{OSD_PARTITIONS, partition};

mod common;
use common::resources;

fn draw(kind: u32, rect: [i32; 4], rec: Vec<u8>, text: Option<&str>) -> Entry {
    Entry::Draw(Draw { kind, rect, rec, dc: 0, tick: 0, text: text.map(str::to_owned) })
}

fn px(r: &Renderer, x: usize, y: usize) -> [u8; 4] {
    let o = 4 * (y * r.canvas.w + x);
    r.canvas.buf[o..o + 4].try_into().unwrap()
}

fn dynamic(attrib: u8) -> Vec<u8> {
    // font 4, pad, string pointer (unused), colour 0xffff0000 (red), attrib, flag 0, gap 0, dots 0
    let mut r = vec![4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, attrib, 0, 0, 0];
    r[8..12].copy_from_slice(&0xffff_0000u32.to_le_bytes());
    r
}

#[test]
fn a_fill_a_bitmap_and_text_land_where_the_rules_put_them() {
    let res = resources();
    let mut r = Renderer::new(&res, 64, 64, 0);
    let fill = 0xff12_3456u32.to_le_bytes().to_vec();
    r.play(
        &[
            draw(2, [1, 1, 4, 2], fill, None),
            draw(4, [10, 1, 4, 4], vec![0, 0], None),
            draw(6, [10, 20, 20, 32], dynamic(1), Some("H")),
            draw(6, [10, 20, 20, 32], dynamic(2), Some("I")),
            draw(2, [40, 40, 4, 4], 0x00ff_ffffu32.to_le_bytes().to_vec(), None),
            draw(5, [0, 0, 8, 8], vec![0; 8], None),
        ],
        &mut |_, _, _| {},
    );
    // fill: each channel cut to 5 bits and widened again: 0x12 -> 0x10, 0x34 -> 0x31, 0x56 -> 0x52
    assert_eq!(px(&r, 1, 1), [0x10, 0x31, 0x52, 255]);
    assert_eq!(px(&r, 4, 2), [0x10, 0x31, 0x52, 255]);
    assert_eq!(px(&r, 5, 2), [0, 0, 0, 0], "outside the rectangle");
    // bitmap 2 x 2 stretched to 4 x 4, nearest neighbour: the red pixel covers the top-left 2 x 2, blue the bottom-right
    assert_eq!(px(&r, 11, 2), [255, 0, 0, 255]);
    assert_eq!(px(&r, 12, 2), [0, 0, 0, 0], "the transparent pixel draws nothing");
    assert_eq!(px(&r, 13, 4), [0, 0, 255, 255]);
    // text: left aligned at x = 10, glyph row 0 pixel 0 at (10, 20); centred "I" (advance 6) starts at 10 + (20 - 6) / 2 = 17
    assert_eq!(px(&r, 10, 20), [0xff, 0, 0, 255]);
    assert_eq!(px(&r, 11, 20), [0, 0, 0, 0]);
    assert_eq!(px(&r, 17, 20), [0xff, 0, 0, 255]);
    // a third of full coverage (85) is drawn on a transparent pixel (threshold 85)
    assert_eq!(px(&r, 17, 25), [0xff, 0, 0, 255]);
    assert_eq!(px(&r, 10, 25), [0, 0, 0, 0], "glyph H has no pixel in row 5");
    // a fill with alpha 0 and kind 5 draw nothing
    assert_eq!(px(&r, 40, 40), [0, 0, 0, 0]);
    let kinds: Vec<_> = r.stats.kinds.iter().map(|k| (k.0, k.1, k.2)).collect();
    assert_eq!(kinds, [(2, 2, 1), (4, 1, 1), (5, 1, 0), (6, 2, 2)]);
}

#[test]
fn each_bitmap_starts_at_a_multiple_of_eight_bytes_from_the_header_end() {
    // bitmap 1 is one pixel (2 bytes) plus 6 junk bytes; bitmap 2 must read its own pixel, not the junk
    let res = resources();
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.play(&[draw(4, [1, 1, 1, 1], vec![1, 0], None), draw(4, [3, 1, 1, 1], vec![2, 0], None)], &mut |_, _, _| {});
    assert_eq!(px(&r, 1, 1), [0, 255, 0, 255]);
    assert_eq!(px(&r, 3, 1), [0, 0, 0, 255], "an opaque black pixel, not the pad bytes");
}

#[test]
fn static_text_comes_from_the_string_container_and_follows_aliases() {
    let res = resources();
    assert_eq!(res.strings.text(0, 0).as_deref(), Some("H"));
    assert_eq!(res.strings.text(1, 1).as_deref(), Some("I"), "language 1 string 1 is an alias of language 0 string 1");
    // static text record: font 4, id 1 -> "I"; colour, attrib 1
    let mut rec = vec![4, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0];
    rec[4..8].copy_from_slice(&0xff00_ff00u32.to_le_bytes());
    let mut r = Renderer::new(&res, 32, 40, 0);
    r.play(&[draw(3, [2, 2, 20, 32], rec, None)], &mut |_, _, _| {});
    assert_eq!(px(&r, 2, 2), [0, 0xff, 0, 255]);
}

#[test]
fn a_mark_sees_the_picture_and_an_idle_ui_state_clears_it() {
    let res = resources();
    let mut r = Renderer::new(&res, 8, 8, 0);
    let mut seen = Vec::new();
    r.play(
        &[
            draw(2, [0, 0, 2, 2], 0xffff_ffffu32.to_le_bytes().to_vec(), None),
            Entry::Mark { label: "open".into(), tick: 1, ui: Some(0x18) },
            Entry::Mark { label: "closed".into(), tick: 2, ui: Some(0x10) },
            Entry::Mark { label: "after".into(), tick: 3, ui: Some(0x10) },
        ],
        &mut |label, _, c| seen.push((label.to_owned(), c.bounds())),
    );
    assert_eq!(seen[0], ("open".to_owned(), Some((0, 0, 2, 2))));
    assert_eq!(seen[1].1, Some((0, 0, 2, 2)), "the mark reports before it clears");
    assert_eq!(seen[2].1, None);
}

#[test]
fn only_the_osd_partitions_can_be_read_and_the_dumps_are_well_formed() {
    assert!(OSD_PARTITIONS.contains(&0x0810) && !OSD_PARTITIONS.contains(&0x0109));
    let e = partition(&[], 0x0109).unwrap_err();
    assert!(e.contains("not an OSD partition"), "{e}");
    let res = resources();
    let mut r = Renderer::new(&res, 16, 16, 0);
    r.play(&[draw(2, [2, 2, 4, 4], 0xff00_ff00u32.to_le_bytes().to_vec(), None)], &mut |_, _, _| {});
    let png = dump::canvas_png(&r.canvas, None);
    assert_eq!(&png[..8], b"\x89PNG\r\n\x1a\n");
    assert_eq!(&png[16..24], [0, 0, 0, 4, 0, 0, 0, 4], "cropped to the 4 x 4 drawn box");
    let art = dump::ascii(&r.canvas, None, 4);
    assert_eq!(art.lines().count(), 2);
    assert_eq!(dump::digest(&r.canvas).len(), 64);
}

#[test]
fn level_bar_parts_are_solid_fills_in_a_plain_style() {
    let res = resources();
    let mut r = Renderer::new(&res, 16, 8, 0);
    let bar = |from: u32, to: u32| {
        let mut rec = vec![0u8; 24];
        rec[..4].copy_from_slice(&from.to_le_bytes());
        rec[4..8].copy_from_slice(&to.to_le_bytes());
        rec[8] = 1;
        rec
    };
    r.play(
        &[
            draw(5, [0, 0, 16, 2], bar(0xffd9_d9d9, 0xffd9_d9d9), None), // track
            draw(5, [0, 0, 12, 2], bar(0xff5b_9bd5, 0xff5b_9bd5), None), // value fill over it
            draw(5, [0, 4, 16, 2], bar(0xff00_0000, 0xffff_ffff), None), // plain style: the first colour
            draw(5, [0, 6, 16, 1], bar(0x00d9_d9d9, 0x00d9_d9d9), None), // alpha 0: nothing
        ],
        &mut |_, _, _| {},
    );
    assert_eq!(px(&r, 13, 1), [222, 222, 222, 255], "track colour, cut to 5 bits per channel");
    assert_eq!(px(&r, 11, 1), [0x5a, 0x9c, 0xd6, 255], "the fill covers the left part");
    assert_eq!([px(&r, 1, 4), px(&r, 15, 4)], [[0, 0, 0, 255]; 2]);
    assert_eq!(px(&r, 1, 6), [0, 0, 0, 0]);
    assert_eq!((r.stats.gradients, r.stats.gradient_note()), (0, None));
    let kinds: Vec<_> = r.stats.kinds.iter().map(|k| (k.0, k.1, k.2)).collect();
    assert_eq!(kinds, [(5, 4, 3)]);
}

/// A record of `len` bytes: two colours and a style.
fn two_colours(from: u32, to: u32, style: u32, len: usize) -> Vec<u8> {
    let mut rec: Vec<u8> = [from, to, style].iter().flat_map(|v| v.to_le_bytes()).collect();
    rec.resize(len, 0);
    rec
}

#[test]
fn gradients_go_from_one_colour_to_the_other_and_are_counted() {
    let res = resources();
    let mut r = Renderer::new(&res, 16, 8, 0);
    let (black, white) = (0xff00_0000, 0xffff_ffff);
    r.play(
        &[
            draw(2, [0, 0, 8, 2], two_colours(black, white, 2, 12), None), // across
            draw(5, [8, 0, 8, 2], two_colours(black, white, 0x16, 24), None), // there and back
            draw(2, [0, 2, 8, 6], two_colours(black, white, 4, 12), None), // down
            draw(2, [8, 2, 6, 6], two_colours(black, white, 0x64, 12), None), // both
        ],
        &mut |_, _, _| {},
    );
    let red = |x: usize, y: usize| px(&r, x, y)[0];
    assert_eq!([0, 1, 7].map(|x| red(x, 1)), [0, 33, 255]);
    assert_eq!([8, 11, 12, 15].map(|x| red(x, 0)), [0, 255, 255, 0]);
    assert_eq!([(0, 2), (7, 2), (3, 4), (7, 7)].map(|(x, y)| red(x, y)), [0, 0, 99, 255]);
    assert_eq!([(8, 2), (13, 2), (8, 7)].map(|(x, y)| red(x, y)), [0, 123, 123]);
    assert!(red(13, 7) >= 247);
    assert_eq!(r.stats.gradients, 4);
    assert_eq!(r.stats.kinds, [(2, 3, 3), (5, 1, 1)]);
    assert!(r.stats.gradient_note().unwrap().starts_with("gradients: 4 painted, approximate"));
}

#[test]
fn what_is_not_a_gradient_stays_as_it_was() {
    let res = resources();
    let mut r = Renderer::new(&res, 16, 8, 0);
    let (blue, white) = (0xff00_00ff, 0xffff_ffff);
    let mut round = two_colours(blue, white, 4, 24);
    (round[0x10], round[0x15]) = (1, 1);
    r.play(
        &[
            draw(2, [0, 0, 8, 1], two_colours(blue, white, 1, 12), None), // plain style
            draw(2, [0, 1, 8, 1], blue.to_le_bytes().to_vec(), None),     // record cut to 4 bytes
            draw(2, [0, 2, 8, 1], two_colours(blue, blue, 2, 12), None),  // one colour twice
            draw(2, [0, 3, 8, 1], two_colours(0, white, 2, 12), None),    // starts transparent: nothing
            draw(5, [0, 4, 8, 1], blue.to_le_bytes().to_vec(), None),     // level bar cut to 4 bytes: nothing
            draw(5, [0, 5, 8, 1], round, None),                           // round corners, two colours: nothing
            draw(5, [0, 6, 8, 1], two_colours(blue, white, 2, 12), None), // level bar cut to 12 bytes: nothing
        ],
        &mut |_, _, _| {},
    );
    for y in 0..7 {
        let want = if y < 3 { [0, 0, 255, 255] } else { [0; 4] };
        assert_eq!((px(&r, 0, y), px(&r, 7, y)), (want, want), "row {y}");
    }
    assert_eq!((r.stats.gradients, r.stats.kinds.clone()), (0, vec![(2, 4, 3), (5, 3, 0)]));
}
