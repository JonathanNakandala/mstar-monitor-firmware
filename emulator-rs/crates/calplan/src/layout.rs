//! What the two calibration areas of the settings EEPROM hold, and what makes a part of them valid.
//! Addresses are EEPROM offsets; read in the firmware.

use crate::Refused;

/// HDR factory tables: four packed final tables, then six 3x3 matrices.
pub const FACTORY_BASE: u32 = 0x8707;
/// Bytes of the factory tables.
pub const FACTORY_SIZE: usize = LUT_COUNT * LUT_SIZE + MATRIX_COUNT * MATRIX_SIZE;
const LUT_COUNT: usize = 4;
const LUT_SIZE: usize = 963;
const MATRIX_COUNT: usize = 6;
const MATRIX_SIZE: usize = 21;
/// Ids of HDR Normal's two records.
pub const MATRIX_ID: u8 = 5;
/// Id of HDR Normal's final table.
pub const LUT_ID: u8 = 0x17;
/// A record id the firmware never asks for, used while a record is being rewritten.
pub const NO_ID: u8 = 0xFF;

/// The calibration record of a CAL slot (the uniformity grid after it is never touched).
pub const CAL_RECORD: usize = 0x3640;
const CAL_HEADER: usize = 15;
const CAL_FLAGS: usize = 14;
/// A count byte no set of flags can match.
pub const NO_COUNT: u8 = 0xFF;

/// EEPROM offset of CAL slot 1 or 2.
///
/// # Errors
/// Another number.
pub fn cal_base(slot: u8) -> Result<u32, Refused> {
    match slot {
        1 => Ok(0x9792),
        2 => Ok(0x1357E),
        _ => Err(Refused::Slot(slot)),
    }
}

/// One unit that is valid or not as a whole: `body` bytes, then the byte that switches it on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Unit {
    /// Offset in the area.
    pub start: usize,
    /// Length.
    pub len: usize,
    /// Offset in the area of the byte that makes the firmware accept the unit.
    pub switch: usize,
    /// The value that makes it rejected.
    pub off: u8,
}

/// The records of the factory tables, in EEPROM order.
#[must_use]
pub fn factory_units() -> Vec<Unit> {
    let lut = (0..LUT_COUNT).map(|i| (i * LUT_SIZE, LUT_SIZE));
    let matrix = (0..MATRIX_COUNT).map(|i| (LUT_COUNT * LUT_SIZE + i * MATRIX_SIZE, MATRIX_SIZE));
    lut.chain(matrix).map(|(start, len)| Unit { start, len, switch: start, off: NO_ID }).collect()
}

/// A CAL record is one unit, switched by its count byte.
#[must_use]
pub fn cal_unit() -> Unit {
    Unit { start: 0, len: CAL_RECORD, switch: CAL_FLAGS, off: NO_COUNT }
}

fn good_record(record: &[u8]) -> bool {
    let Some((tail, rest)) = record.split_last_chunk::<2>().map(|(rest, tail)| (tail, rest)) else {
        return false;
    };
    let data = rest.get(1..).unwrap_or_default();
    let check = data.iter().fold(0u8, |a, b| a ^ b);
    let blank = data.windows(2).all(|w| w.first() == w.last());
    *tail == [check, 0] && !blank
}

/// Offsets (in the area) of HDR Normal's records, each found exactly once with a good check.
///
/// # Errors
/// Wrong length, or a record that is missing, double or bad.
pub fn hdr_records(tables: &[u8]) -> Result<[Unit; 2], Refused> {
    if tables.len() != FACTORY_SIZE {
        return Err(Refused::Length { got: tables.len(), want: FACTORY_SIZE });
    }
    let find = |id: u8, len: usize| {
        let mut found = factory_units().into_iter().filter(|u| u.len == len && tables.get(u.start) == Some(&id));
        match (found.next(), found.next()) {
            (Some(u), None) if tables.get(u.start..u.start + u.len).is_some_and(good_record) => Ok(u),
            _ => Err(Refused::Record(id)),
        }
    };
    Ok([find(MATRIX_ID, MATRIX_SIZE)?, find(LUT_ID, LUT_SIZE)?])
}

/// The 3x3 of a matrix record (each row an output), as the firmware's loader reads the words.
#[must_use]
pub fn matrix_words(record: &[u8]) -> Vec<i32> {
    record
        .get(1..19)
        .unwrap_or_default()
        .as_chunks::<2>()
        .0
        .iter()
        .map(|w| {
            let raw = i16::from_le_bytes(*w);
            let v = i32::from(raw);
            if v & 0x1000 == 0 { v } else { (v & 0xFFF) - 0x1000 }
        })
        .collect()
}

/// Is a CAL record one the firmware will load: the count byte equals the number of set flags.
///
/// # Errors
/// Wrong length, a flag that is neither 0 nor 1, or a wrong count.
pub fn check_cal(record: &[u8]) -> Result<(), Refused> {
    if record.len() != CAL_RECORD {
        return Err(Refused::Length { got: record.len(), want: CAL_RECORD });
    }
    let header = record.get(..CAL_HEADER).unwrap_or_default();
    let flags = header.get(..CAL_FLAGS).unwrap_or_default();
    let set: usize = flags.iter().map(|&b| usize::from(b == 1)).sum();
    if flags.iter().any(|&b| b > 1) || set == 0 || header.get(CAL_FLAGS).copied().map(usize::from) != Some(set) {
        return Err(Refused::CalHeader);
    }
    Ok(())
}
