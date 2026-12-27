//! The application's input timing recognition table: what the firmware names when a signal arrives. It is not what the
//! monitor advertises, and not a complete list of what it accepts.
//!
//! Found by its structure, the same in every `MStar` application of the library: records of 20 bytes (flags, 0, mode
//! id, 0, line rate in 0.1 kHz, frame rate in 0.1 Hz, htotal, vtotal, hstart, vstart) preceded by a table of
//! (width, height) indexed by mode id. A run is accepted only when line rate = frame rate x vtotal for 40 records in a
//! row, and sizes only when one table length fits every one of those records.

use crate::bytes::le16;

const STRIDE: usize = 20;
const MIN_RUN: usize = 40;

/// One record.
#[derive(Clone, Debug, PartialEq)]
pub struct Timing {
    /// Mode id.
    pub id: u32,
    /// Active size from the size table.
    pub size: Option<(u32, u32)>,
    /// Vertical rate in Hz.
    pub v_hz: f64,
    /// Line rate in kHz.
    pub h_khz: f64,
    /// Total pixels per line and lines per frame.
    pub total: (u32, u32),
    /// Two fields per frame.
    pub interlaced: bool,
    /// Line rate, frame rate and vtotal agree.
    pub consistent: bool,
}

/// The table.
#[derive(Clone, Debug)]
pub struct Table {
    /// Offset of the first record in the region.
    pub offset: usize,
    /// Records in order.
    pub records: Vec<Timing>,
}

struct Raw {
    id: u32,
    hf: u32,
    vf: u32,
    total: (u32, u32),
}

/// A record by shape only.
fn raw(data: &[u8], offset: usize) -> Option<Raw> {
    let bytes = data.get(offset..offset + STRIDE)?;
    let f = |i: usize| le16(bytes, 2 * i);
    let record = Raw { id: f(2), hf: f(4), vf: f(5), total: (f(6), f(7)) };
    let shape = f(1) == 0
        && f(3) == 0
        && record.id < 200
        && (100..=3000).contains(&record.hf)
        && (200..=2500).contains(&record.vf)
        && (301..=8000).contains(&record.total.0)
        && (200..=3000).contains(&record.total.1);
    shape.then_some(record)
}

/// 1.0 for progressive, 0.5 for interlaced records.
fn ratio(r: &Raw) -> f64 {
    f64::from(r.hf) * 100.0 / (f64::from(r.vf) / 10.0 * f64::from(r.total.1))
}

fn agrees(r: &Raw) -> bool {
    let x = ratio(r);
    (x - 1.0).abs() < 0.02 || (x - 0.5).abs() < 0.02
}

fn size_at(d: &[u8], table: usize, entries: usize, id: u32) -> Option<(u32, u32)> {
    let o = table.checked_sub(4 * entries)? + 4 * id as usize;
    Some((le16(d.get(o..o + 4)?, 0), le16(d.get(o..o + 4)?, 2)))
}

/// The number of entries of the size table that fits every consistent record, if exactly one does.
fn size_entries(d: &[u8], table: usize, records: &[Raw]) -> Option<usize> {
    let most = records.iter().map(|r| r.id).max()? as usize;
    let fits = |n: &usize| {
        records.iter().filter(|r| agrees(r)).all(|r| {
            size_at(d, table, *n, r.id)
                .is_some_and(|(w, h)| w < r.total.0 && w * 5 > r.total.0 * 2 && h >= 200 && h * 100 < r.total.1 * 101)
        })
    };
    let all: Vec<usize> = (most + 1..most + 40).filter(fits).collect();
    match all.as_slice() {
        [one] => Some(*one),
        _ => None,
    }
}

/// The table of `data`, when there is one.
#[must_use]
pub fn locate(data: &[u8]) -> Option<Table> {
    let strict = |o: usize| raw(data, o).is_some_and(|r| agrees(&r));
    let offset = (0..data.len()).step_by(2).find(|o| (0..MIN_RUN).all(|k| strict(o + k * STRIDE)))?;
    let raws: Vec<Raw> = (0..).map_while(|k| raw(data, offset + k * STRIDE)).collect();
    let entries = size_entries(data, offset, &raws);
    let records = raws
        .iter()
        .map(|r| Timing {
            id: r.id,
            size: entries.and_then(|n| size_at(data, offset, n, r.id)),
            v_hz: f64::from(r.vf) / 10.0,
            h_khz: f64::from(r.hf) / 10.0,
            total: r.total,
            interlaced: (ratio(r) - 0.5).abs() < 0.02,
            consistent: agrees(r),
        })
        .collect();
    Some(Table { offset, records })
}
