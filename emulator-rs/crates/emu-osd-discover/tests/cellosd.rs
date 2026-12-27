//! The engine model on synthetic stores (default tier), and on the KTC and GP27U images (ignored tier; skips
//! when the firmware library image is absent). No vendor data: the synthetic glyphs are generated here, and the image tests
//! assert counts, rectangles and string indices only.
#![allow(clippy::unwrap_used, clippy::indexing_slicing, clippy::cast_possible_truncation)]

use emu_osd_discover::cellosd::capture::{MMIO, Recorder, Write, cold_machine};
use emu_osd_discover::cellosd::check;
use emu_osd_discover::cellosd::engine::{CELL_H, CELL_W, Engine};
use std::path::PathBuf;

/// A one-byte store to a register handle.
fn w(handle: u32, value: u8) -> Write {
    let addr = MMIO + handle * 2 - (handle & 1);
    Write { pc: 0, addr, size: 1, value: u32::from(value) }
}

struct Script(Vec<Write>);

impl Script {
    fn reg16(&mut self, handle: u32, v: u16) {
        self.0.extend([w(handle, v as u8), w(handle + 1, (v >> 8) as u8)]);
    }

    fn address(&mut self, at: u16) {
        self.0.push(w(0x10_1c68, 0));
        self.reg16(0x10_1c66, at);
    }

    fn data(&mut self, sel: u8, bytes: &[u8]) {
        self.0.push(w(0x10_1c68, sel));
        self.0.extend(bytes.iter().map(|&b| w(0x10_1c66, b)));
    }
}

/// A canvas of 48 x 36, fonts from line 4, 1 bit below code 8 and 2 bits below code 16; window 1 is two cells by one.
fn scene() -> Script {
    let mut s = Script(Vec::new());
    for (reg, v) in [(0x04, 48), (0x06, 36), (0x08, 4), (0x0a, 8), (0x0c, 16)] {
        s.reg16(0x10_1c00 + reg, v);
    }
    // palette entries 1 = red, 2 = green, 44..48 = four blues
    s.data(0x0a, &[1]);
    s.data(0x0d, &[255, 0, 0, 0, 255, 0]);
    s.data(0x0a, &[44]);
    s.data(0x0d, &[0, 0, 10, 0, 0, 20, 0, 0, 30, 0, 0, 40]);
    // code 2 at 1 bit: the top row is solid, the rest empty (nine 24-bit words, two rows each)
    let mut one = vec![0u8; 27];
    (one[0], one[1]) = (0xff, 0xf0);
    s.address((4 + 3 * 2) << 2);
    s.data(3, &one);
    // code 8 at 2 bits: every pixel of row r has value r % 4 (one word a row)
    let two: Vec<u8> = (0..CELL_H).flat_map(|r| [0x55 * (r % 4) as u8; 3]).collect();
    s.address((4 + 3 * 8) << 2);
    s.data(3, &two);
    // cells 1 and 2: codes 2 and 8, attributes 0x12 and 44
    for (cell, code, attr) in [(1u16, 2u8, 0x12u8), (2, 8, 44)] {
        s.address(cell);
        s.data(2, &[attr]);
        s.address(cell);
        s.0.extend([w(0x10_1c68, 1), w(0x10_1c67, 0), w(0x10_1c66, code)]);
    }
    for (off, v) in [(4, 12), (6, 18), (8, 36), (10, 36), (0x10, 1)] {
        s.reg16(0x10_1d20 + off, v);
    }
    s.0.extend([w(0x10_1d32, 2), w(0x10_1d20, 1)]);
    s
}

fn pixel(e: &Engine, x: usize, y: usize) -> [u8; 4] {
    let f = e.render().0;
    f.rgba[4 * (y * f.w + x)..][..4].try_into().unwrap()
}

#[test]
fn synthetic_stores_draw_both_depths() {
    let mut e = Engine::default();
    e.apply(&scene().0);
    let (f, missing) = e.render();
    assert_eq!((f.w, f.h, missing), (48, 36, 0));
    assert_eq!(e.window(1).cells(), (2, 1));
    assert_eq!(pixel(&e, 0, 0), [0, 0, 0, 0], "outside the window");
    assert_eq!(pixel(&e, 12, 18), [255, 0, 0, 255], "set pixel: high nibble");
    assert_eq!(pixel(&e, 12, 19), [0, 255, 0, 255], "clear pixel: low nibble");
    assert_eq!(pixel(&e, 24, 18), [0, 0, 10, 255]);
    assert_eq!(pixel(&e, 24, 18 + 3), [0, 0, 40, 255]);
    assert!(e.unknown.is_empty());
}

#[test]
fn missing_glyphs_are_counted_and_a_disabled_window_is_not_drawn() {
    let mut e = Engine::default();
    let mut s = scene();
    s.address(2);
    s.0.extend([w(0x10_1c68, 1), w(0x10_1c67, 0), w(0x10_1c66, 5)]);
    e.apply(&s.0);
    assert_eq!(e.render().1, 1);
    e.apply(&[w(0x10_1d20, 0)]);
    assert!(e.render().0.rgba.iter().all(|&b| b == 0));
}

#[test]
fn a_strip_is_found_in_the_one_bit_cells_only() {
    let mut e = Engine::default();
    e.apply(&scene().0);
    let (mw, mh, mask) = check::ink(&e, 1);
    assert_eq!((mw, mh), (2 * CELL_W, CELL_H));
    let mut strip = vec![0; 3 * CELL_H];
    strip[..3].fill(1);
    assert_eq!(check::find((mw, mh, &mask), 3, &strip), Some((0, 0)));
    strip[CELL_H * 3 - 1] = 1;
    assert_eq!(check::find((mw, mh, &mask), 3, &strip), None);
    assert_eq!(check::find((mw, mh, &mask), 3, &[0; 3 * CELL_H]), None);
}

struct Board {
    image: &'static str,
    id: &'static str,
    learn: bool,
    state: u32,
    key_index: u32,
    key: &'static str,
    ui: u8,
    canvas: (usize, usize),
    found: &'static [usize],
}

/// Boots from power-on with the watch in place, opens one menu and checks its frame.
fn menu(b: &Board) {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/mstar/mst9u4").join(b.image);
    let Ok(flash) = emu_core::dump::read(path) else { return };
    let mut m = cold_machine(&flash, b.learn).unwrap();
    let mut r = Recorder::start(&mut m, &[b.state, b.state + 1, b.key_index]).unwrap();
    let mut e = Engine::default();
    r.boot(&mut m).unwrap();
    e.apply(&r.take(&mut m));
    m.post_event("source_plug_dp1").unwrap();
    // two waits, as the walk does: where a wait ends decides which pass first sees the key
    r.wait(&mut m, 20_000).unwrap();
    r.wait(&mut m, 6_000).unwrap();
    e.apply(&r.take(&mut m));
    assert!(!e.window(1).on, "idle");
    assert!(r.tap(&mut m, b.key, 4000, 1500).unwrap());
    e.apply(&r.take(&mut m));
    assert_eq!(m.read_memory(b.state, 1).unwrap()[0], b.ui);
    assert_eq!(e.canvas(), b.canvas);
    assert!(e.window(1).on);
    assert_eq!(e.render().1, 0, "every cell has a glyph");
    let spec = emu_osd::OsdMap::embedded_gop(b.id).unwrap().text_source.unwrap();
    let text = emu_osd::textsrc::TextSource::load(&m, spec).unwrap();
    let strings = text.page_strings(u32::from(b.ui), 0).unwrap();
    let (mw, mh, mask) = check::ink(&e, 1);
    let found: Vec<usize> = (0..strings.len())
        .filter(|&i| {
            let (sw, strip) = text.strip(&strings[i]);
            check::find((mw, mh, &mask), sw, &strip).is_some()
        })
        .collect();
    assert_eq!(found, b.found);
    r.close(&mut m);
}

#[test]
#[ignore = "needs the firmware library image"]
fn ktc_main_menu_from_captured_stores() {
    menu(&Board {
        image: "ktc-m27p20p/ktc-m27p20p_M2720-2.0.3A_update-image_e1c8ae48a9ad.bin",
        id: "ktc-m27p20p",
        learn: false,
        state: 0x44_18a4,
        key_index: 0x44_1996,
        key: "raw_08",
        ui: 0x1c,
        canvas: (2400, 1350),
        found: &[10, 11, 12, 13, 25, 26, 27],
    });
}

#[test]
#[ignore = "needs the firmware library image"]
fn gp27u_menu_from_captured_stores() {
    menu(&Board {
        image: "cooler-master-gp27u/cooler-master-gp27u_1.45_update-image_b9695ae252f7.bin",
        id: "cooler-master-gp27u",
        learn: true,
        state: 0x45_068c,
        key_index: 0x45_0782,
        key: "raw_02",
        ui: 0x16,
        canvas: (2560, 1440),
        found: &[0, 3, 4, 6, 8, 9, 10, 11, 12, 13, 14],
    });
}
