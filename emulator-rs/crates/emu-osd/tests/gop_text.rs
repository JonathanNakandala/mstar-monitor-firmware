//! Default tier: the glyph-cell text source and the second-family renderer on a synthetic memory (no vendor bytes).

#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use emu_osd::gop::GopEvent;
use emu_osd::gopdraw::render;
use emu_osd::map::OsdMap;
use emu_osd::textsrc::TextSource;
use serde_json::json;

const BASE: u32 = 0x1000;

/// Three glyphs (records at 0x1000, offsets at 0x1020), a string table of two languages at 0x1040 (blobs 0x1060, 0x1068).
fn memory() -> Vec<u8> {
    let mut b = vec![0u8; 0x80];
    let mut put = |at: usize, words: &[u16]| {
        words.iter().enumerate().for_each(|(i, w)| b[at + 2 * i..at + 2 * i + 2].copy_from_slice(&w.to_le_bytes()));
    };
    put(0, &[0x00, 9 << 12 | 0xfff, 9 << 12]); // glyph 0: advance 12
    put(6, &[0x33, 9 << 12 | 0x100, 9 << 12]); // glyph 1: left 3, right 3: advance 6, one pixel gap before it
    put(12, &[0x8022, 9 << 12 | 0x800, 9 << 12]); // glyph 2: bit 15 set: no gap; advance 8
    put(0x20, &[0, 3, 6, 9]);
    let rec = |at: usize, b: &mut Vec<u8>, p: u32, l: u16| {
        b[at..at + 4].copy_from_slice(&p.to_le_bytes());
        b[at + 4..at + 6].copy_from_slice(&l.to_le_bytes());
    };
    rec(0x40, &mut b, 0x1060, 5);
    rec(0x48, &mut b, 0x1068, 4);
    b[0x60..0x65].copy_from_slice(&[1, 2, 0, 2, 0]);
    b[0x68..0x6c].copy_from_slice(&[2, 0, 1, 0]);
    b
}

fn map_json() -> String {
    json!({
        "schema": "emu.osd.map/1", "board": "synthetic",
        "draw": {"pc": 0x100, "kind_reg": 5, "record_reg": 3, "dc_reg": 4, "rect_reg": 6, "record_bytes": 16, "rect_order": "ltrb"},
        "family": {"name": "gop-windows", "geom": {"pc": 0x100, "type_reg": 5},
                   "focus": {"pc": 0x200, "index_reg": 3, "entry_reg": 4, "entry_stride": "0x30", "focus_byte": "0x300"}},
        "state": {"ui_state": "0x2f0", "focus_byte": "0x300", "idle_ui": 6},
        "canvas": {"width": 400, "height": 300},
        "text_source": {
            "kind": "application-glyph-cells",
            "glyphs": {"offsets_at": "0x1020", "records_at": "0x1000", "count": 3},
            "string_tables": [{"at": "0x1040", "languages": 2}],
            "page_tables": [{"at": "0x0", "entries": 0x19, "states": [{"ui_state": 24, "table": "0x1040"}]}],
            "language": {"english_index": 0}, "zoom": {"value": 2}
        }
    })
    .to_string()
}

fn source() -> (OsdMap, TextSource) {
    let map = OsdMap::parse(&map_json()).unwrap();
    let t = TextSource::new(map.text_source.clone().unwrap(), BASE, memory());
    (map, t)
}

#[test]
fn the_second_family_fields_parse_and_first_family_maps_stay_first_family() {
    let (map, _) = source();
    let g = map.gop.unwrap();
    assert_eq!(g.rect_order, emu_osd::RectOrder::Ltrb);
    assert_eq!(
        (g.focus.unwrap().pc, g.focus.unwrap().stride, g.focus_byte, g.idle_ui),
        (0x200, 0x30, Some(0x300), Some(6))
    );
    assert_eq!((map.show, map.focus_word, map.canvas), (0x200, Some(0x300), (400, 300)));
    assert!(OsdMap::for_board("dell-up2718q").unwrap().gop.is_none());
    assert!(OsdMap::parse(&map_json().replace("application-glyph-cells", "elsewhere")).is_err());
}

#[test]
fn strings_come_from_the_page_table_by_ui_state_and_language() {
    let (_, t) = source();
    assert_eq!(t.page_strings(24, 0).unwrap(), [vec![1, 2], vec![2]]);
    assert_eq!(t.page_strings(24, 1).unwrap(), [vec![2], vec![1]]);
    assert!(t.page_strings(24, 2).is_none(), "no third language");
    assert!(t.page_strings(25, 0).is_none(), "no page for that state");
}

#[test]
fn a_strip_places_ink_widths_with_the_header_gap_rule() {
    let (_, t) = source();
    assert_eq!(t.strip(&[1, 2]).0, 14, "6 + 8: glyph 2 has bit 15 set, no gap");
    assert_eq!(t.strip(&[2, 1]).0, 15, "8 + 1 gap + 6");
    let (w, px) = t.strip(&[1]);
    assert_eq!((px[0], px[w], px[10 * w]), (1, 1, 0), "glyph 1: ink at its first column in rows 0..9 only");
    assert_ne!(t.digest(0), t.digest(1));
    assert_eq!(t.digest(0), t.digest(0));
    // the independent reference emulator computed the same digest on the same memory
    assert_eq!(t.digest(0), "8a7a5cfed9ec72da89319006024c40052aa5ea3b83a8f726f2e50303d7a96c55");
}

#[test]
fn a_marker_draws_the_page_in_the_largest_window_and_idle_clears() {
    let (map, t) = source();
    let ev = vec![
        GopEvent::Win { wtype: 0, ltrb: [10, 200, 20, 250] },
        GopEvent::Win { wtype: 1, ltrb: [0, 50, 0, 50] },
        GopEvent::Item { index: 0, col: 1, row: 1, text: true },
        GopEvent::Item { index: 1, col: 1, row: 3, text: true },
        GopEvent::Item { index: 2, col: 1, row: 5, text: false },
        GopEvent::Mark { label: "open".into(), ui: Some(24), focus: Some(1) },
        GopEvent::Mark { label: "idle".into(), ui: Some(6), focus: Some(0) },
    ];
    let f = render(&ev, &map, &t, 0);
    let px = |i: usize, x: usize, y: usize| f[i].canvas.buf[4 * (y * 400 + x)..4 * (y * 400 + x) + 4].to_vec();
    assert_eq!((f[0].drawn, f[0].total), (2, 2));
    assert_eq!(px(0, 11, 21), [24, 26, 32, 255], "window background");
    assert_eq!(px(0, 11, 128), [38, 86, 160, 255], "focus bar on item 1 (row 3 at zoom 2: y = 20 + 3 * 36)");
    assert_eq!(
        px(0, 34, 56),
        [235, 235, 235, 255],
        "ink: x = 10 + 12 * 2, y = 20 + 36; glyph 1 starts at its left bearing"
    );
    assert_eq!(px(0, 5, 5), [0, 0, 0, 0], "outside every window");
    assert!(f[1].canvas.buf.iter().all(|&b| b == 0), "the idle state draws nothing");
}
