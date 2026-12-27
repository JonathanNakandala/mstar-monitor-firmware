//! PIP / PBP rows. Rust only: the Python scenario port has no such row.
//!
//! Like the OSD rows these need no scenario-layer register: the stock `apply_multiwindow_mode` runs on the booted
//! machine. What the firmware reaches that the strict table lacks is three bytes of the scaler window bank and the HDMI
//! GCP window; [`WindowBankPort`] serves them (a plain byte latch, GCP window reads 0) so strict mode no longer stops
//! (whether the real bank reads back what was written is [U]).
//! A row is data parsed from the spec (`pip_pbp_spec.json`), the only source of the expected numbers; the typed
//! `sets` per row are in code. Every row is `proposed`: the numbers are runs of the stock code, none is measured.
//! Evidence tags: [C] code or run, [I] inferred, [U] unknown.

use super::osd_rows::{SETTINGS_PTR, Set};
use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use serde_json::Value;
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

/// The checked-in spec (research result, data only).
const EMBEDDED: &str = include_str!("../../../../data/input-model/pip_pbp.json");

/// Listing labels of the stock functions (run-time = label + 0x3800, see `osd_rows::run_addr`) [C].
pub mod label {
    /// `apply_multiwindow_mode()`.
    pub const APPLY: u32 = 0x26_793D;
    /// `pip_video_swap()`.
    pub const SWAP: u32 = 0x26_7C45;
    /// `vcp_apply_multiwindow_mode()` (DDC E9 set).
    pub const VCP_APPLY: u32 = 0x26_7B58;
    /// `window_count()`: 1 for off, 2 for PIP and PBP.
    pub const WINDOW_COUNT: u32 = 0x26_3EFC;
}
/// Window records: base, stride, count; byte 0 = in use [C].
pub const RECORDS: u32 = 0x4E_D96C;
/// Stride of a window record.
pub const RECORD_STRIDE: u32 = 0xA0;
/// DDC E9 request byte read by the VCP apply (RAM) [C].
pub const VCP_REQUEST: u32 = 0x46_E08B;
/// Settings offsets: mode, window, main input, sub input, Smart HDR word, size, x low, HDR status, location [C].
pub mod at {
    /// Mode: 0 off, 1 PIP, 2 PBP.
    pub const MODE: u32 = 0xC56;
    /// Main input.
    pub const MAIN: u32 = 0xC58;
    /// Sub input.
    pub const SUB: u32 = 0xC59;
    /// Size: 0 small, 1 large, 2 PBP.
    pub const SIZE: u32 = 0xC5D;
    /// Window x, low byte.
    pub const X_LOW: u32 = 0xC65;
    /// Location: 1 top-right.
    pub const LOCATION: u32 = 0xCD5;
    /// Smart HDR word (bit 15 = on), high byte at +1.
    pub const HDR: u32 = 0xC3B;
    /// HDR status code (0x12 after a PBP apply with Smart HDR on).
    pub const HDR_STATUS: u32 = 0xCE8;
}
/// GPIO byte of handle 0x434: bits 0 and 1 are the PBP pins (0xC8 or 0xCB) [C run].
pub const PIN_BYTE: u32 = 0xA000_0868;
/// HPD ladder bytes of HDMI 1 and 2 (handles 0x2F40, 0x3140), dropped for 650 ms on every apply [C].
pub const HPD_BYTES: [u32; 2] = [0xA000_5E80, 0xA000_6280];
/// The strict-mode stops, now served by [`WindowBankPort`].
pub const STOPS: [u32; 3] = [0xA020_5629, 0xA020_5C08, 0xA02E_6055];

/// What a row does.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// Set the bytes, run the apply.
    Apply,
    /// PBP with inputs 1 and 2, then the video swap: inputs 2 and 1.
    Swap,
    /// PBP and both USB hosts: the apply, then the USB toggle returns 1.
    UsbTwoHosts,
    /// DDC E9 = 0x24 from off: mode 2, size 2, fit 1.
    DdcE9Set,
}

/// What the spec says the apply leaves behind (fields the row lacks are `None`).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Expect {
    /// Window records in use, four of them.
    pub records: Option<[u8; 4]>,
    /// `window_count()`.
    pub count: Option<u8>,
    /// Low byte of the window x position.
    pub x_low: Option<u8>,
    /// Byte 0xA0000868.
    pub pins: Option<u8>,
    /// DDC E9 get value.
    pub e9: Option<u8>,
}

/// One row.
#[derive(Clone, Debug)]
pub struct Row {
    /// Row id.
    pub id: String,
    /// What it does.
    pub kind: Kind,
    /// Set first, in order.
    pub sets: Vec<Set>,
    /// The spec numbers.
    pub expect: Expect,
}

fn s(offset: u32, value: u8) -> Set {
    Set::Setting { offset, value }
}

/// `(kind, sets)` per row id.
fn setup(id: &str) -> Option<(Kind, Vec<Set>)> {
    Some(match id {
        "pip_off" => (Kind::Apply, vec![s(at::MODE, 0)]),
        "pip_small_top_right" => (Kind::Apply, vec![s(at::MODE, 1), s(at::SIZE, 0), s(at::LOCATION, 1), s(at::SUB, 1)]),
        "pip_large_top_right" => (Kind::Apply, vec![s(at::MODE, 1), s(at::SIZE, 1)]),
        "pbp" => (Kind::Apply, vec![s(at::MODE, 2), s(at::SIZE, 2)]),
        "video_swap_pbp" => (Kind::Swap, vec![s(at::MODE, 2), s(at::MAIN, 1), s(at::SUB, 2)]),
        "pip_with_usb_two_hosts" => (Kind::UsbTwoHosts, vec![s(at::MODE, 2)]),
        "ddc_e9_set_pbp_from_off" => (Kind::DdcE9Set, vec![s(at::MODE, 0)]),
        _ => return None,
    })
}

fn bad(why: &str) -> EmuError {
    EmuError::InvalidImage(format!("pip pbp spec: {why}"))
}

/// The leading `0x..` number of a spec string such as `"0xcb (0x434 bits 0,1 set)"`.
fn hex_byte(v: &Value) -> Option<u8> {
    let text = v.as_str()?.split_whitespace().next()?.strip_prefix("0x")?;
    u8::from_str_radix(text, 16).ok()
}

fn expect_of(v: &Value) -> Expect {
    let Some(e) = v.get("expected_records").filter(|e| e.is_object()) else { return Expect::default() };
    let records = e.get("window_records").and_then(Value::as_array).and_then(|a| {
        let b: Vec<u8> = a.iter().filter_map(|n| u8::try_from(n.as_u64()?).ok()).collect();
        b.try_into().ok()
    });
    Expect {
        records,
        count: e.get("window_count").and_then(Value::as_u64).and_then(|n| u8::try_from(n).ok()),
        x_low: e.get("S+0xc65_low").and_then(hex_byte),
        pins: e.get("gpio_0xa0000868").and_then(hex_byte),
        e9: e.get("ddc_E9_get").and_then(hex_byte),
    }
}

/// The 7 rows of the checked-in spec, in spec order.
///
/// # Errors
/// `InvalidImage` if the spec does not parse or a row id is unknown (a test keeps that from happening).
pub fn rows() -> EmuResult<Vec<Row>> {
    let v: Value = serde_json::from_str(EMBEDDED).map_err(|e| bad(&e.to_string()))?;
    let list = v.get("scenarios").and_then(Value::as_array).ok_or_else(|| bad("scenarios"))?;
    list.iter()
        .map(|r| {
            let id = r.get("id").and_then(Value::as_str).ok_or_else(|| bad("row id"))?;
            let (kind, sets) = setup(id).ok_or_else(|| bad(&format!("row {id}")))?;
            Ok(Row { id: id.to_owned(), kind, sets, expect: expect_of(r) })
        })
        .collect()
}

/// One row by id.
///
/// # Errors
/// `InvalidArgument` for an unknown id, or as [`rows`].
pub fn row_by_id(id: &str) -> EmuResult<Row> {
    rows()?.into_iter().find(|r| r.id == id).ok_or_else(|| EmuError::InvalidArgument(format!("unknown PIP row {id}")))
}

/// Settings pointer, re-exported for the machine side.
pub const SETTINGS: u32 = SETTINGS_PTR;

/// Shared per-byte `(reads, writes)` counts of a [`WindowBankPort`].
pub type Seen = Rc<RefCell<BTreeMap<u32, (u32, u32)>>>;

/// Serves the three [`STOPS`] bytes: a latch that reads back the last write (0 at first); the GCP window byte is a
/// latch too, so a write there would read back, but the firmware only reads it (the deep-colour test) [I].
/// Accesses are counted per byte `(reads, writes)` for the tests; the count is shared.
pub struct WindowBankPort {
    latch: BTreeMap<u32, u8>,
    seen: Seen,
}

impl WindowBankPort {
    /// A port and its shared access count.
    #[must_use]
    pub fn new() -> (Self, Seen) {
        let seen = Rc::new(RefCell::new(BTreeMap::new()));
        (Self { latch: STOPS.iter().map(|&a| (a, 0)).collect(), seen: Rc::clone(&seen) }, seen)
    }
}

impl MmioPort for WindowBankPort {
    fn owns(&self, addr: u32) -> bool {
        STOPS.contains(&addr)
    }

    fn read(&mut self, addr: u32, _size: u32) -> EmuResult<u32> {
        self.seen.borrow_mut().entry(addr).or_default().0 += 1;
        Ok(u32::from(self.latch.get(&addr).copied().unwrap_or(0)))
    }

    fn write(&mut self, addr: u32, _size: u32, value: u32) -> EmuResult<()> {
        self.seen.borrow_mut().entry(addr).or_default().1 += 1;
        self.latch.insert(addr, value as u8);
        Ok(())
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn the_spec_has_the_7_rows_with_their_numbers() {
        let all = rows().unwrap();
        assert_eq!(all.len(), 7);
        let pbp = row_by_id("pbp").unwrap();
        assert_eq!(pbp.expect.records, Some([1, 1, 0, 0]));
        assert_eq!((pbp.expect.count, pbp.expect.pins, pbp.expect.e9), (Some(2), Some(0xCB), Some(0x24)));
        let small = row_by_id("pip_small_top_right").unwrap();
        assert_eq!((small.expect.x_low, small.expect.pins, small.expect.e9), (Some(0xC0), Some(0xC8), Some(0x21)));
        assert_eq!(row_by_id("pip_off").unwrap().expect.e9, Some(0));
        assert!(row_by_id("nope").is_err());
    }

    #[test]
    fn the_port_serves_the_three_stops_as_latches_and_counts() {
        let (mut p, seen) = WindowBankPort::new();
        assert!(STOPS.iter().all(|&a| p.owns(a)) && !p.owns(0xA020_5628));
        assert_eq!(p.read(STOPS[0], 1).unwrap(), 0);
        p.write(STOPS[1], 1, 1).unwrap();
        assert_eq!(p.read(STOPS[1], 1).unwrap(), 1);
        assert_eq!(seen.borrow()[&STOPS[1]], (1, 1));
        assert_eq!(seen.borrow()[&STOPS[0]], (1, 0));
    }
}
