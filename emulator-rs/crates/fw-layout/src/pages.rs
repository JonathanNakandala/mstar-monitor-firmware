//! Where bytes of a program command can land.

use crate::{PAGE, SECTOR};

/// The sector that holds `address`.
#[must_use]
pub fn sector_of(address: i64) -> i64 {
    address - address.rem_euclid(SECTOR)
}

/// Where a full-page program at `address` goes if its a2 byte is lost.
#[must_use]
pub fn landing_page(address: i64) -> i64 {
    (address >> 8 & 0xFF) << 16
}

/// The page that a repeated 02 turns a program at `address` into.
#[must_use]
pub fn padding_page_of(address: i64) -> i64 {
    0x02_0000 | ((address >> 8 & 0xFFFF) & !(PAGE - 1))
}

/// `(start, end)` that a repeated 02 programs while the module sector at `area` is written.
#[must_use]
pub fn module_landing(area: i64) -> (i64, i64) {
    let start = padding_page_of(area) | (area >> 8 & 0xFF);
    (start, start + 17)
}
