//! Scaling. Placement and mouse mapping at 1x, 2x, 3x, Retina and fit; nearest and smooth drawing; the View menu and keys.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::app;
use emu_window::command::{Command, Zoom, keymap};
use emu_window::frame::Frame;
use emu_window::input::Key;
use emu_window::menu;
use emu_window::scale::{Placement, ScaleMode, ViewScale, render};

fn z(n: u8) -> ViewScale {
    ViewScale { mode: ScaleMode::Zoom(n), smooth: false }
}

#[test]
fn a_click_on_the_drawn_button_hits_it_at_every_scale() {
    let (a, _) = app();
    let (fw, fh) = a.window_size();
    let frame = (fw as usize, fh as usize);
    let fit = ViewScale { mode: ScaleMode::Fit, smooth: false };
    for (v, win_scale, dpi) in
        [(z(1), 1.0, 1.0), (z(2), 2.0, 1.0), (z(3), 3.0, 1.0), (z(1), 2.0, 2.0), (z(2), 4.0, 2.0), (fit, 2.5, 1.0)]
    {
        let win = ((f64::from(fw) * win_scale) as u32, (f64::from(fh) * win_scale) as u32);
        let p = Placement::new(v, win, frame, dpi);
        for label in ["OK", "UP", "DOWN", "BACK", "POWER", "BUTTON1", "PLUG", "UNPLUG"] {
            let (cx, cy) = a.button_centre(label).unwrap();
            // the middle of that frame pixel in window pixels
            let (wx, wy) = (
                f64::from(p.off_x) + (f64::from(cx) + 0.5) * p.ppx,
                f64::from(p.off_y) + (f64::from(cy) + 0.5) * p.ppx,
            );
            let got = p.to_frame(wx, wy);
            assert_eq!(got, (cx, cy), "{label} at {v:?} dpi {dpi}");
            assert_eq!(a.button_label_at(got.0, got.1).as_deref(), Some(label));
        }
    }
}

#[test]
fn fit_keeps_the_aspect_and_centres() {
    let fit = ViewScale { mode: ScaleMode::Fit, smooth: false };
    let p = Placement::new(fit, (400, 100), (100, 50), 1.0);
    assert!((p.ppx - 2.0).abs() < 1e-9);
    assert_eq!((p.dest, p.off_x, p.off_y), ((200, 100), 100, 0));
    assert_eq!(z(2).wanted_size((100, 50), 2.0), Some((400, 200)), "2x on Retina: 2 points per pixel, 4 physical");
    assert_eq!(fit.wanted_size((100, 50), 1.0), None);
}

#[test]
fn nearest_repeats_pixels_and_smooth_blends_and_the_rest_is_black() {
    let f = Frame { w: 2, h: 1, px: vec![0x00_00_00, 0xff_ff_ff] };
    let p = Placement::new(z(2), (6, 2), (2, 1), 1.0);
    let mut out = vec![9; 12];
    render(&f, &p, false, &mut out, 6, 2);
    assert_eq!(out[..6], [0, 0, 0, 0xff_ff_ff, 0xff_ff_ff, 0]);
    assert_eq!(out[0], 0, "letterbox column is black");
    let mut sm = vec![9; 12];
    render(&f, &p, true, &mut sm, 6, 2);
    assert!(sm[2] > 0 && sm[2] < 0xff_ff_ff && sm[3] > sm[2], "{sm:x?}");
}

#[test]
fn keys_and_view_menu_items_reach_the_same_zoom() {
    assert_eq!(keymap(Key::Char('+')), Some(Command::Zoom(Zoom::In)));
    assert_eq!(keymap(Key::Char('=')), Some(Command::Zoom(Zoom::In)));
    assert_eq!(keymap(Key::Char('-')), Some(Command::Zoom(Zoom::Out)));
    assert_eq!(keymap(Key::Char('0')), Some(Command::Zoom(Zoom::Fit)));
    assert_eq!(keymap(Key::Char('z')), Some(Command::Smooth));
    assert_eq!(menu::command("zoom:3"), Some(Command::Zoom(Zoom::Times(3))));
    assert_eq!(menu::command("zoom:fit"), Some(Command::Zoom(Zoom::Fit)));
    let (mut a, _) = app();
    assert_eq!(a.view_scale(), ViewScale::default());
    a.run(Command::Zoom(Zoom::Times(2))).unwrap();
    assert_eq!(a.view_scale().mode, ScaleMode::Zoom(2));
    a.run(Command::Zoom(Zoom::In)).unwrap();
    a.run(Command::Zoom(Zoom::In)).unwrap();
    assert_eq!(a.view_scale().mode, ScaleMode::Zoom(4));
    a.run(Command::Zoom(Zoom::Fit)).unwrap();
    a.run(Command::Zoom(Zoom::Out)).unwrap();
    assert_eq!(a.view_scale().mode, ScaleMode::Zoom(1), "out of fit lands on 1x");
    a.run(Command::Smooth).unwrap();
    assert!(a.view_scale().smooth);
    let tree = a.menu_tree();
    for id in ["zoom:1", "zoom:2", "zoom:3", "zoom:fit", "zoom:in", "zoom:out", "smooth"] {
        assert!(tree.find(id).is_some(), "{id}");
    }
    assert_eq!(tree.find("zoom:1").unwrap().checked, Some(true));
    assert_eq!(tree.find("smooth").unwrap().checked, Some(true));
    assert!(tree.menus.iter().any(|m| m.title == "View"));
}

/// Repeated rows are copied: every output pixel is still the one its own centre falls on.
#[test]
#[allow(clippy::cast_precision_loss)]
fn an_enlarged_picture_is_the_same_row_by_row() {
    let mut f = Frame::new(7, 5, 0);
    for (i, px) in f.px.iter_mut().enumerate() {
        *px = i as u32 + 1;
    }
    let p = Placement::new(ViewScale::default(), (37, 29), (f.w, f.h), 1.0);
    let mut out = vec![0xFFFF_u32; 37 * 29];
    render(&f, &p, false, &mut out, 37, 29);
    let at = |d: usize, off: i32, n: usize| {
        let s = ((d as f64 + 0.5 - f64::from(off)) / p.ppx).floor();
        (s >= 0.0 && (s as usize) < n).then_some(s as usize)
    };
    for y in 0..29 {
        for x in 0..37 {
            let want = at(y, p.off_y, f.h).zip(at(x, p.off_x, f.w)).map_or(0, |(sy, sx)| f.px[sy * f.w + sx]);
            assert_eq!(out[y * 37 + x], want, "({x}, {y})");
        }
    }
}
