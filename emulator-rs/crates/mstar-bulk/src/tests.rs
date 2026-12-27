//! Edge cases; equality with the Python reference is tested from Python (`test_bulkcore.py`).

use crate::pixels::{Format, from_rgba, to_rgba};
use crate::runs::{Run, shared};
use crate::{font, pixels};

/// A store of `count` glyphs of two words each, followed by its `T1` array.
fn store(count: u16) -> Vec<u8> {
    let mut out = Vec::new();
    for _ in 0..count {
        for w in [0x0011u16, 0xF000 | 1] {
            out.extend(w.to_le_bytes());
        }
        out.extend(0x3002u16.to_le_bytes());
    }
    for i in 0..count {
        out.extend((i * 3).to_le_bytes());
    }
    out
}

#[test]
fn finds_a_synthetic_font() {
    let app = store(20);
    let found = font::find(&app, 8).map(|f| (f.t1_at, f.w_at, f.count));
    assert_eq!(found, Some((120, 0, 20)));
    assert_eq!(font::find(&app, 40), None);
    assert_eq!(font::find(&[0; 512], 8), None);
    assert_eq!(font::find(&[], 8), None);
}

#[test]
fn pixel_formats() {
    assert_eq!(to_rgba(Format::Argb1555, &[0xFF, 0x7F]), [255, 255, 255, 0]);
    assert_eq!(to_rgba(Format::I8, &[7]), [7, 7, 7, 255]);
    assert_eq!(from_rgba(Format::Argb4444, &[255, 0, 0, 255]), [0x00, 0xFF]);
    assert_eq!(pixels::Format::from_byte(4), None);
}

#[test]
fn a_run_is_extended_both_ways() {
    let a: Vec<u8> = (0..200u16).map(|i| (i % 251) as u8).collect();
    let mut b = vec![0xEE; 7];
    b.extend(a.iter().skip(3).take(150));
    assert_eq!(shared(&a, &b, 95), vec![Run { a: 3, b: 7, len: 150 }]);
    assert!(shared(&a, &b[..40], 95).is_empty());
    assert!(shared(&a[..40], &b, 95).is_empty());
}
