//! Also the window's routing for the other families on fake boards (no vendor bytes, no
//! firmware): the support table and the picker, the OSD engine stores carried in the log, the cell painter in the loop, and the
//! panel of a board that has no OK, UP and DOWN roles.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::embedded;
use emu_osd::cell::FIRST_HANDLE;
use emu_osd::log::Entry;
use emu_window::app::App;
use emu_window::cell_painter::CellPainter;
use emu_window::family::{Kind, support, support_for};
use emu_window::frame::View;
use emu_window::input::{Controls, Input, Key};
use emu_window::library::{Root, scan_roots};
use emu_window::sim::{Batch, Painter, Sim, Status};
use std::io::{Seek, SeekFrom, Write};
use std::path::Path;

#[test]
fn the_support_table_names_the_six_families_and_nothing_else() {
    let kind = |b: &str| support(b).map(|s| s.kind);
    assert_eq!(kind("dell-up2718q"), Some(Kind::Dell));
    assert_eq!(kind("dell-up3218k"), Some(Kind::Up3218k));
    assert_eq!(kind("dell-up3218k-m2t102"), Some(Kind::Up3218k));
    assert_eq!(kind("ktc-m27p20p"), Some(Kind::Cell));
    assert_eq!(kind("cooler-master-gp27u"), Some(Kind::Cell));
    assert_eq!(kind("samsung-odyssey-g5"), Some(Kind::Samsung));
    assert_eq!(kind("dough-spectrum-one"), Some(Kind::Cell));
    assert!(support_for("samsung-odyssey-g5", None).is_none(), "an unlisted Samsung build has no map");
    assert_eq!(support_for("samsung-odyssey-g5", Some("1012.1")).unwrap().startup, "source_present");
    for b in ["lg-28mq780", "hp-u28", "nothing"] {
        assert!(kind(b).is_none(), "{b}");
    }
    assert_eq!(support("ktc-m27p20p").unwrap().label, "OSD with icons, colour order inferred");
    assert_eq!(support("cooler-master-gp27u").unwrap().view.crop, [960, 480, 1600, 920]);
    assert_eq!(support("dell-up2718q").unwrap().view, View::DELL_MENU, "the Dell view is unchanged");
    for b in ["dell-up3218k", "dell-up3218k-m2t102"] {
        let s = support(b).unwrap();
        let m = s.map.as_ref().unwrap();
        assert!(m.gop.is_none() && m.partitions == emu_osd::res::Containers::UP3218K, "{b}");
    }
}

fn image_of(board: &str, path: &Path) {
    let b = embedded(board).unwrap();
    let mut f = std::fs::File::create(path).unwrap();
    f.set_len(u64::from(b.flash.present)).unwrap();
    for c in &b.identify.checks {
        f.seek(SeekFrom::Start(u64::from(c.at))).unwrap();
        f.write_all(&c.bytes).unwrap();
    }
}

#[test]
fn the_picker_enables_the_four_families_with_a_label_and_greys_the_rest_with_a_reason() {
    let d = std::env::temp_dir().join(format!("window_picker_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    let boards =
        ["dell-up2718q", "ktc-m27p20p", "cooler-master-gp27u", "dell-up3218k", "dell-up3218k-m2t102", "lg-28mq780"];
    for b in boards {
        image_of(b, &d.join(format!("{b}.bin")));
    }
    let found = scan_roots(&[Root { dir: d.clone(), depth: 0 }]);
    let get = |b: &str| found.iter().find(|c| c.name == format!("{b}.bin")).unwrap();
    for b in &boards[..5] {
        let c = get(b);
        assert!(c.runnable && c.board.as_deref() == Some(*b), "{b}: {c:?}");
        assert!(c.note.is_empty() && !c.support.is_empty(), "{b}");
        assert!(c.label().ends_with(&c.support), "{}", c.label());
    }
    assert_eq!(get("ktc-m27p20p").support, "OSD with icons, colour order inferred");
    let lg = get("lg-28mq780");
    assert!(!lg.runnable && lg.note.contains("no OSD map") && lg.support.is_empty(), "{lg:?}");
}

/// Engine stores: `(register handle, byte)` in the packed form of the log.
#[derive(Default)]
struct Stores(Vec<(u16, u8)>);

impl Stores {
    fn reg(&mut self, handle: u32, v: u8) {
        self.0.push((u16::try_from(handle - FIRST_HANDLE).unwrap(), v));
    }

    fn reg16(&mut self, handle: u32, v: u16) {
        let [lo, hi] = v.to_le_bytes();
        self.reg(handle, lo);
        self.reg(handle + 1, hi);
    }

    /// Selects the address registers, writes `at`, then selects `sel`.
    fn at(&mut self, at: u16, sel: u8) {
        self.reg(0x10_1c68, 0);
        self.reg16(0x10_1c66, at);
        self.reg(0x10_1c68, sel);
    }
}

/// A 48 x 36 canvas, window 1 of one cell at (12, 18) showing a solid 1-bit glyph of code 1 in palette entry 3 (red).
fn scene() -> Vec<(u16, u8)> {
    let mut s = Stores::default();
    for (reg, v) in [(0x04, 48), (0x06, 36), (0x08, 4), (0x0a, 8), (0x0c, 16)] {
        s.reg16(0x10_1c00 + reg, v);
    }
    s.reg(0x10_1c68, 0x0a);
    s.reg(0x10_1c66, 3);
    s.reg(0x10_1c68, 0x0d);
    for b in [255, 0, 0] {
        s.reg(0x10_1c66, b);
    }
    s.at((4 + 3) << 2, 3); // font line of code 1
    (0..27).for_each(|_| s.reg(0x10_1c66, 0xff));
    s.at(1, 2); // attribute of cell 1
    s.reg(0x10_1c66, 0x30);
    s.at(1, 1); // code of cell 1
    s.reg(0x10_1c67, 0);
    s.reg(0x10_1c66, 1);
    for (off, v) in [(4, 12), (6, 18), (8, 24), (10, 36), (0x10, 1)] {
        s.reg16(0x10_1d20 + off, v);
    }
    s.reg(0x10_1d32, 1);
    s.reg(0x10_1d20, 1);
    s.0
}

#[test]
fn engine_stores_survive_the_log_and_a_trimmed_export_drops_them() {
    let entries = vec![Entry::Cell { writes: scene(), tick: 7 }];
    let back = emu_osd::log::from_json(&emu_osd::log::to_json("b", &entries, true)).unwrap();
    assert_eq!(back, entries);
    assert!(!emu_osd::log::to_json("b", &entries, false).to_string().contains("\"w\""), "vendor art");
}

/// A KTC-like board: EXIT, POWER and raw keys, no OK, UP or DOWN. A key makes the firmware draw the scene.
struct Board {
    pressed: Vec<String>,
    open: bool,
    tick: u32,
}

impl Sim for Board {
    fn events(&self) -> Vec<String> {
        let keys = ["exit", "power", "raw_04", "raw_08", "raw_10", "raw_20", "raw_40"];
        let mut v: Vec<String> = keys.iter().map(|k| format!("key_press_{k}")).collect();
        v.extend(["key_release_all", "source_plug_dp1", "source_unplug_dp1"].map(String::from));
        v
    }
    fn press(&mut self, key: &str) -> Result<(), String> {
        self.pressed.push(key.to_owned());
        self.open = true;
        Ok(())
    }
    fn release(&mut self) -> Result<(), String> {
        Ok(())
    }
    fn event(&mut self, _: &str) -> Result<(), String> {
        Ok(())
    }
    fn run(&mut self, ticks: u32) -> Result<Batch, String> {
        self.tick += ticks;
        let mut entries = vec![];
        if std::mem::take(&mut self.open) {
            entries.push(Entry::Cell { writes: scene(), tick: self.tick });
        }
        Ok(Batch { entries, status: Status { tick: self.tick, ui: Some(24), menu: None, focus: Some(1) } })
    }
}

#[test]
fn a_board_without_the_dell_roles_gets_a_button_and_a_digit_for_every_key() {
    let events = Board { pressed: vec![], open: false, tick: 0 }.events();
    let c = Controls::for_events(&events);
    let labels: Vec<&str> = c.buttons.iter().map(|b| b.label.as_str()).collect();
    assert_eq!(labels, ["BACK", "POWER", "RAW_04", "RAW_08", "RAW_10", "RAW_20", "RAW_40", "PLUG", "UNPLUG"]);
    assert_eq!(c.button_for(Key::Char('1')), Some(2), "the first free digit is the first extra key");
    assert_eq!(c.button_for(Key::Char('5')), Some(6));
    assert_eq!(c.button_for(Key::Escape), Some(0));
}

#[test]
fn the_loop_draws_the_engine_stores_from_the_log_and_a_key_reaches_the_board() {
    let view = View { crop: [0, 0, 48, 36], down: 1, background: 0x10_20_30, opacity: 63 };
    let mut app = App::new(Board { pressed: vec![], open: false, tick: 0 }, CellPainter::default(), view, 100);
    app.on_input(Input::KeyDown(Key::Char('2'))).unwrap(); // RAW_08
    app.on_input(Input::KeyUp(Key::Char('2'))).unwrap();
    for _ in 0..5 {
        app.tick().unwrap();
    }
    let shown = app.window_frame();
    let px = |x: usize, y: usize| shown.px[y * shown.w + x];
    assert_eq!(px(12, 18), 0xff_00_00, "the glyph's colour");
    assert_eq!(px(5, 5), 0x10_20_30, "outside the window: the view's background");
}

#[test]
fn a_reset_painter_is_empty_until_the_log_is_replayed() {
    let log = [Entry::Cell { writes: scene(), tick: 0 }];
    let mut p = CellPainter::default();
    assert!(p.paint(&log));
    let drawn = p.canvas().buf.clone();
    p.reset();
    assert_eq!(p.canvas().buf.len(), 0);
    assert!(p.paint(&log));
    assert_eq!((p.canvas().buf.clone(), p.unpainted()), (drawn, 0));
}
