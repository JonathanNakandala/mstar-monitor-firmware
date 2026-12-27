//! Plans the EEPROM writes of a calibration change, and refuses what it does not understand. It has no device access:
//! input is two images of one area (what is there, what is wanted), output is an ordered list of small writes.
//!
//! Order: every unit that changes is first switched off (record id or CAL count byte), then its body is written, then
//! it is switched on. A write cut short therefore leaves each unit old, switched off, or new: the firmware then uses
//! its defaults (HDR) or treats the slot as uncalibrated, never a mixture. Running the plan again, or the restore plan,
//! completes it. A power cut during one EEPROM page write can still damage that page (neighbouring records share
//! pages); only a full backup covers that.

mod layout;

use std::collections::BTreeSet;

pub use layout::{
    CAL_RECORD, FACTORY_BASE, FACTORY_SIZE, LUT_ID, MATRIX_ID, NO_COUNT, NO_ID, Unit, cal_base, cal_unit, check_cal,
    factory_units, hdr_records, matrix_words,
};

/// Bytes of one `C0 02` frame (the restore tool's default chunk).
pub const MAX_WRITE: usize = 16;
/// The page size the firmware's EEPROM driver splits at.
pub const PAGE: u32 = 128;

/// Why no plan is made.
#[derive(Debug, thiserror::Error, PartialEq, Eq)]
pub enum Refused {
    /// Wrong size.
    #[error("{got} bytes, expected {want}")]
    Length {
        /// Given.
        got: usize,
        /// Needed.
        want: usize,
    },
    /// No such slot.
    #[error("no CAL slot {0}")]
    Slot(u8),
    /// An HDR record is missing, double, blank or has a bad check byte.
    #[error("HDR record {0:#04x}: not exactly one record with a good check")]
    Record(u8),
    /// A CAL header the firmware would not load.
    #[error("CAL record header: flags must be 0 or 1 and the count byte must equal the flags set")]
    CalHeader,
    /// A change outside HDR Normal's two records, or a record moved.
    #[error("offset {0:#07x} changes something other than HDR Normal's matrix and table")]
    Outside(u32),
    /// A matrix that is not plausible.
    #[error("matrix value {0} is outside -4095..4095 or a row does not sum to 1024 within 64")]
    Matrix(i32),
}

/// One `C0 02` write.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Write {
    /// EEPROM offset.
    pub offset: u32,
    /// At most [`MAX_WRITE`] bytes, within one page.
    pub data: Vec<u8>,
}

/// The writes, in the order they must be sent.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Plan {
    /// Ordered writes.
    pub writes: Vec<Write>,
}

impl Plan {
    /// Bytes sent.
    #[must_use]
    pub fn bytes(&self) -> usize {
        self.writes.iter().map(|w| w.data.len()).sum()
    }

    /// (distinct pages, the most write cycles any one page takes). Each frame is one page cycle.
    #[must_use]
    pub fn wear(&self) -> (usize, usize) {
        let pages: BTreeSet<u32> = self.writes.iter().map(|w| w.offset / PAGE).collect();
        let worst = pages.iter().map(|p| self.writes.iter().filter(|w| w.offset / PAGE == *p).count()).max();
        (pages.len(), worst.unwrap_or(0))
    }

    fn push(&mut self, base: u32, at: usize, data: &[u8]) {
        let mut offset = base + u32::try_from(at).unwrap_or(u32::MAX);
        let mut rest = data;
        while !rest.is_empty() {
            let room = (PAGE - offset % PAGE) as usize;
            let (head, tail) = rest.split_at(rest.len().min(MAX_WRITE).min(room));
            self.writes.push(Write { offset, data: head.to_vec() });
            offset += u32::try_from(head.len()).unwrap_or(0);
            rest = tail;
        }
    }

    /// Writes that turn `current` into `target` (both of one area at `base`), unit by unit. Bytes outside `units`
    /// must be equal. All switched-off writes come first and all switch-on writes last.
    fn build(base: u32, units: &[Unit], current: &[u8], target: &[u8]) -> Self {
        let span = |u: &Unit, image: &[u8]| image.get(u.start..u.start + u.len).map(<[u8]>::to_vec).unwrap_or_default();
        let changed: Vec<&Unit> = units.iter().filter(|u| span(u, current) != span(u, target)).collect();
        let mut plan = Self::default();
        for u in &changed {
            if current.get(u.switch) != Some(&u.off) {
                plan.push(base, u.switch, &[u.off]);
            }
        }
        for u in &changed {
            let mut run: Option<usize> = None;
            for at in u.start..=u.start + u.len {
                let differs = at < u.start + u.len && at != u.switch && current.get(at) != target.get(at);
                match (run, differs) {
                    (None, true) => run = Some(at),
                    (Some(from), false) => {
                        plan.push(base, from, target.get(from..at).unwrap_or_default());
                        run = None;
                    }
                    _ => {}
                }
            }
        }
        for u in &changed {
            if let Some(value) = target.get(u.switch).filter(|&&v| v != u.off) {
                plan.push(base, u.switch, &[*value]);
            }
        }
        plan
    }
}

fn same_length(current: &[u8], target: &[u8], want: usize) -> Result<(), Refused> {
    for image in [current, target] {
        if image.len() != want {
            return Err(Refused::Length { got: image.len(), want });
        }
    }
    Ok(())
}

fn check_matrix(record: &[u8]) -> Result<(), Refused> {
    let words = matrix_words(record);
    if let Some(&v) = words.iter().find(|v| !(-4095..=4095).contains(*v)) {
        return Err(Refused::Matrix(v));
    }
    for row in words.chunks(3) {
        let sum: i32 = row.iter().sum();
        if (sum - 1024).abs() > 64 {
            return Err(Refused::Matrix(sum));
        }
    }
    Ok(())
}

/// A new calibration of HDR Normal: `current` must hold good records, and `target` may differ only inside them.
///
/// # Errors
/// See [`Refused`].
pub fn plan_hdr(current: &[u8], target: &[u8]) -> Result<Plan, Refused> {
    same_length(current, target, FACTORY_SIZE)?;
    let old = hdr_records(current)?;
    let new = hdr_records(target)?;
    if old != new {
        return Err(Refused::Record(MATRIX_ID));
    }
    if let Some(at) = (0..FACTORY_SIZE)
        .find(|&i| current.get(i) != target.get(i) && !old.iter().any(|u| i >= u.start && i < u.start + u.len))
    {
        return Err(Refused::Outside(FACTORY_BASE + u32::try_from(at).unwrap_or(0)));
    }
    let [matrix, _] = new;
    check_matrix(target.get(matrix.start..matrix.start + matrix.len).unwrap_or_default())?;
    Ok(Plan::build(FACTORY_BASE, &old, current, target))
}

/// Puts the factory tables back to a backup, from any current content (an interrupted write included).
///
/// # Errors
/// A wrong length, or a backup whose HDR records are not good.
pub fn plan_hdr_restore(current: &[u8], backup: &[u8]) -> Result<Plan, Refused> {
    same_length(current, backup, FACTORY_SIZE)?;
    hdr_records(backup)?;
    Ok(Plan::build(FACTORY_BASE, &factory_units(), current, backup))
}

/// Writes a CAL record (the first `0x3640` bytes of a slot). `restore` accepts a target that the firmware reads as an
/// empty slot, so that an originally empty slot can be put back.
///
/// # Errors
/// See [`Refused`].
pub fn plan_cal(slot: u8, current: &[u8], target: &[u8], restore: bool) -> Result<Plan, Refused> {
    let base = cal_base(slot)?;
    same_length(current, target, CAL_RECORD)?;
    if !restore {
        check_cal(target)?;
    }
    Ok(Plan::build(base, &[cal_unit()], current, target))
}
