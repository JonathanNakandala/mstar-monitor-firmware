//! The line rules on the model alone; the whole path on a machine is `tests/dcache.rs`.

use super::model::{Hw, Model, spans};
use super::report::Kind;

const ENGINE: Hw = Hw { by: "bdma", pc: 0x100, icount: 1 };

/// What the firmware's routine does over `[at, at + len]`.
fn flush_range(m: &mut Model, at: u32, len: u32) {
    let mut a = at;
    loop {
        for way in 0..4 {
            m.way(a, way, true, false, 0, true);
        }
        for way in 0..4 {
            m.way(a, way, false, true, 0, true);
        }
        if a >= at + len {
            break;
        }
        a += 16;
    }
}

fn kinds(m: &Model) -> Vec<Kind> {
    m.findings.list().iter().map(|f| f.kind).collect()
}

#[test]
fn spans_give_the_bytes_of_each_line() {
    assert_eq!(spans(0x1e, 4).collect::<Vec<_>>(), [(1, 0xc000), (2, 0x0003)]);
    assert_eq!(spans(0x20, 0).count(), 0);
}

#[test]
fn an_engine_reading_unflushed_bytes_is_found_and_a_flush_removes_it() {
    let mut m = Model::new();
    m.cpu(true, 0x1000, 4, 0x10, 1);
    m.hw(false, 0x1004, 4, ENGINE);
    assert!(kinds(&m).is_empty(), "other bytes of the line are in memory as expected");
    m.hw(false, 0x1000, 4, ENGINE);
    assert_eq!(kinds(&m), [Kind::UnflushedRead]);
    assert_eq!(m.findings.list()[0].resident, 1);
    let mut m = Model::new();
    m.cpu(true, 0x1000, 0x40, 0x10, 1);
    flush_range(&mut m, 0x1000, 0x40);
    m.hw(false, 0x1000, 0x40, ENGINE);
    assert!(kinds(&m).is_empty());
}

#[test]
fn three_ways_are_not_a_flush() {
    let mut m = Model::new();
    m.cpu(true, 0x1000, 4, 0x10, 1);
    for way in 0..3 {
        m.way(0x1000, way, true, false, 0, true);
    }
    m.hw(false, 0x1000, 4, ENGINE);
    assert_eq!(kinds(&m), [Kind::UnflushedRead]);
}

#[test]
fn a_load_after_an_engine_store_needs_an_invalidate() {
    let mut m = Model::new();
    m.cpu(false, 0x2000, 4, 0x10, 1);
    m.hw(true, 0x2000, 16, ENGINE);
    m.cpu(false, 0x2000, 4, 0x20, 2);
    assert_eq!(kinds(&m), [Kind::StaleRead]);
    let mut m = Model::new();
    m.cpu(false, 0x2000, 4, 0x10, 1);
    m.hw(true, 0x2000, 16, ENGINE);
    m.address(0x2000, false, true, 0, true);
    m.cpu(false, 0x2000, 4, 0x20, 2);
    assert!(kinds(&m).is_empty());
    // a line never brought in cannot be stale
    let mut m = Model::new();
    m.hw(true, 0x3000, 16, ENGINE);
    m.cpu(false, 0x3000, 4, 0x20, 2);
    assert!(kinds(&m).is_empty());
}

#[test]
fn a_dirty_destination_and_a_discarded_store_are_found() {
    let mut m = Model::new();
    m.cpu(true, 0x4000, 4, 0x10, 1);
    m.hw(true, 0x4008, 4, ENGINE);
    assert_eq!(kinds(&m), [Kind::DirtyUnderHwWrite]);
    let mut m = Model::new();
    m.cpu(true, 0x4000, 4, 0x10, 1);
    m.address(0x4000, false, true, 0, true);
    assert_eq!(kinds(&m), [Kind::DirtyDiscarded]);
    let mut m = Model::new();
    m.cpu(true, 0x4000, 4, 0x10, 1);
    m.way(0x4000, 0, false, true, 0, true);
    assert!(kinds(&m).is_empty(), "one way may not be the line's");
}

#[test]
fn evicted_lines_are_still_reported_but_not_as_resident() {
    let mut m = Model::new();
    m.cpu(true, 0, 4, 0x10, 1);
    for way in 1..=4 {
        m.cpu(false, way * 0x800, 4, 0x20, 2);
    }
    m.hw(false, 0, 4, ENGINE);
    let f = m.findings.list();
    assert_eq!((f[0].kind, f[0].resident), (Kind::UnflushedRead, 0));
}

#[test]
fn a_later_flush_does_not_hide_a_lost_store() {
    let mut m = Model::new();
    m.cpu(true, 0x1000, 4, 0x10, 1);
    for way in 0..4 {
        m.way(0x1000, way, false, true, 0x20, true);
    }
    for way in 0..4 {
        m.way(0x1000, way, true, false, 0x30, true);
    }
    let f = m.findings.list();
    assert_eq!((f.len(), f[0].kind, f[0].trigger_pc), (1, Kind::DirtyDiscarded, 0x20));
}

#[test]
fn an_invalidate_with_the_cache_off_is_initialisation() {
    let mut m = Model::new();
    m.cpu(true, 0x1000, 4, 0x10, 1);
    for way in 0..4 {
        m.way(0x1000, way, false, true, 0x20, false);
    }
    assert!(kinds(&m).is_empty());
    assert_eq!(m.init_discarded, 1);
}
