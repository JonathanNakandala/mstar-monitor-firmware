//! Zone grids other than the Dell's: borders, statistics on uneven divisions, and the stages on tiny grids.
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use fald_core::{Dimmer, Firmware, Frame, Grid, Layout, Params, Spatial, patterns};

const GRIDS: [(usize, usize); 6] = [(1, 1), (8, 1), (24, 16), (32, 18), (64, 36), (7, 5)];

#[test]
fn limits_and_parsing() {
    assert_eq!(Layout::parse("32x18"), Layout::new(32, 18));
    assert_eq!(Layout::parse("64X36").unwrap().zones(), 2304);
    for bad in ["0x4", "129x1", "1x73", "32", "axb", "-1x2"] {
        assert!(Layout::parse(bad).is_none(), "{bad}");
    }
    assert_eq!(Layout::default(), Layout::DELL);
}

#[test]
fn block_stats_match_a_plain_loop() {
    let mut frame = patterns::starfield();
    frame.fill(500, 1700, 300, 1100, 77);
    for (cols, rows) in GRIDS {
        let layout = Layout::new(cols, rows).unwrap();
        let (xs, ys) = (layout.x_edges(), layout.y_edges());
        assert_eq!((xs[0], xs[cols], ys[0], ys[rows]), (0, 3840, 0, 2160));
        let (avg, peak) = frame.block_stats_on(layout);
        assert_eq!((avg.width(), avg.height()), (cols, rows));
        for zy in 0..rows {
            for zx in 0..cols {
                let (mut sum, mut top, mut n) = (0_i64, 0_i64, 0_i64);
                for y in ys[zy]..ys[zy + 1] {
                    for &v in &frame.data()[y * 3840 + xs[zx]..y * 3840 + xs[zx + 1]] {
                        sum += i64::from(v);
                        top = top.max(i64::from(v));
                        n += 1;
                    }
                }
                assert_eq!((avg.at(zx, zy), peak.at(zx, zy)), (sum / n, top), "{cols}x{rows} zone {zx},{zy}");
            }
        }
    }
    assert_eq!(frame.block_stats_on(Layout::DELL), frame.block_stats());
}

#[test]
fn stages_work_on_every_grid() {
    for (cols, rows) in GRIDS {
        for spatial in [Spatial::Blur, Spatial::Rings, Spatial::None] {
            let p = Params { spatial, budget: i64::MAX / 4096, ..Params::default() };
            let mut d = Dimmer::new(Firmware::default(), p);
            let full = Grid::new(cols, rows, 255);
            let (duty, _) = d.steady(&full, &full);
            assert!(duty.data().iter().all(|&v| v == 1600), "{cols}x{rows} {spatial:?}");
            assert_eq!(d.frame(&full, &full).0.len(), cols * rows);
        }
    }
    let _ = Frame::blank(0);
}
