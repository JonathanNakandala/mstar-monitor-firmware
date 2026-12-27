//! USB select and host-detect rows. Rust only: the Python scenario port has no such row.
//!
//! The firmware never talks to the USB5734 hub. It reads two host-detect bits of GPIO 0x424 (byte 0xA0000848, bit 0 host
//! A, bit 1 host B) and drives the select pins in GPIO 0x42c (byte 0xA0000858). The EEPROM bit-bang port owns the same
//! 0x424 byte (bits 4 and 5), so a detect model has to be merged into it: [`HostDetectPort`] ORs a settable level into
//! the reads and leaves everything else to the EEPROM port. The level defaults to 0, the old behaviour.
//! A row is data: the bytes to set and the numbers the stock route must produce, parsed from the spec.
//! Evidence tags: [C] code or run, [I] inferred, [U] unknown (the electrical polarity of the detect inputs is [U]).

use crate::Region;
use crate::gpio_i2c::{BASE, GpioI2c, SIZE};
use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult, Width};
use serde_json::Value;
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// The checked-in spec (research result, data only).
const EMBEDDED: &str = include_str!("../../../../data/input-model/usb_select.json");

/// GPIO input byte (0x424): detect bits 0 and 1, EEPROM SCL and SDA on bits 4 and 5 [C].
pub const DETECT_REG: u32 = 0xA000_0848;
/// GPIO output latch (0x42c) [C].
pub const SELECT_REG: u32 = 0xA000_0858;
/// GPIO output enable (0x42e), 0 = drive [C].
pub const ENABLE_REG: u32 = 0xA000_085C;
/// The detect bits.
pub const DETECT_MASK: u8 = 0x03;

/// Listing labels (run-time = label + 0x3800) [C].
pub mod label {
    /// `usb_upstream_route`.
    pub const ROUTE: u32 = 0x27_8E7B;
    /// `usb_upstream_poll` (main loop).
    pub const POLL: u32 = 0x27_8F3E;
    /// `update_power_gpio`.
    pub const POWER: u32 = 0x27_8C86;
    /// `usb_select_toggle`.
    pub const TOGGLE: u32 = 0x27_8BD9;
    /// The re-route after the toggle.
    pub const REROUTE: u32 = 0x27_9079;
}
/// RAM: last route result (0 none, 1 port A, 2 port B).
pub const CACHE: u32 = 0x46_BB3E;
/// RAM: 1 = USB follows the sub window input.
pub const FOLLOWS_SUB: u32 = 0x46_E0E1;
/// RAM: AP power state (2 = standby entry).
pub const POWER_STATE: u32 = 0x46_BAE0;
/// RAM: remembers that the power pins were driven.
pub const POWER_LATCH: u32 = 0x3E_6747;
/// Settings offsets: PIP/PBP mode, main and sub input, input assigned to port A and to port B [C].
pub const PIP_MODE: u32 = 0xC56;
/// Main input.
pub const MAIN_INPUT: u32 = 0xC58;
/// Sub input.
pub const SUB_INPUT: u32 = 0xC59;
/// Input assigned to port A.
pub const PORT_A_INPUT: u32 = 0xCE9;
/// Input assigned to port B.
pub const PORT_B_INPUT: u32 = 0xCEA;

/// The GPIO bytes with the EEPROM on them and a host-detect level OR-ed into 0x424 (as a port of the register file).
/// The level is shared, so a test sets it while the machine runs; bits other than 0 and 1 are masked off.
pub struct HostDetectPort {
    gpio: Rc<RefCell<GpioI2c>>,
    level: Rc<Cell<u8>>,
}

impl HostDetectPort {
    /// The port over `gpio` reading the detect level from `level`.
    #[must_use]
    pub fn new(gpio: Rc<RefCell<GpioI2c>>, level: Rc<Cell<u8>>) -> Self {
        Self { gpio, level }
    }
}

fn width(size: u32) -> EmuResult<Width> {
    Width::from_bytes(size as usize).ok_or_else(|| EmuError::InvalidArgument(format!("access size {size}")))
}

impl MmioPort for HostDetectPort {
    fn owns(&self, addr: u32) -> bool {
        (BASE..BASE + SIZE).contains(&addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let mut value = self.gpio.borrow_mut().read(addr - BASE, width(size)?)?;
        if (addr..addr + size).contains(&DETECT_REG) {
            value |= u32::from(self.level.get() & DETECT_MASK) << (8 * (DETECT_REG - addr));
        }
        Ok(value)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        self.gpio.borrow_mut().write(addr - BASE, width(size)?, value)
    }
}

/// What a row checks.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// One route call on the detect level (and settings) the row sets.
    Route,
    /// PBP with two hosts: the toggle returns 1, flips the sub flag and re-routes.
    ToggleBoth,
    /// PIP off or one host: the toggle returns 0 and changes nothing.
    ToggleOff,
    /// Host A routed, then pulled: the poll routes "none".
    Hotplug,
    /// Power state 2: bits 5 and 2 low once, high again on leaving.
    Power,
    /// PM `0x6fba` modes 0, 1 and 2 (documented, run on the 8051 model).
    PmStandby,
}

/// One thing a row sets before the stock code runs.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Set {
    /// A byte of the settings block (`S + offset`).
    Setting {
        /// Offset into `S`.
        offset: u32,
        /// The byte.
        value: u8,
    },
    /// A RAM byte.
    Ram {
        /// Run-time address.
        addr: u32,
        /// The byte.
        value: u8,
    },
}

/// What the route leaves behind (the spec's `emulated_expect`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Route {
    /// Bit 1 of 0x42c: 1 = port A.
    pub bit1: u8,
    /// Bit 4 of 0x42c: 1 = no host routed.
    pub bit4: u8,
    /// Whether bit 7 is pulsed low.
    pub pulse: bool,
    /// RAM `0x46bb3e`.
    pub cache: u8,
}

/// One row.
#[derive(Clone, Debug)]
pub struct Row {
    /// Row id.
    pub id: String,
    /// What it checks.
    pub kind: Kind,
    /// The detect level (bits 0 and 1) the row serves; for the hotplug row the level before the pull.
    pub detect: u8,
    /// What is set first, in order.
    pub sets: Vec<Set>,
    /// The route result, for the rows that have one in the spec.
    pub expect: Option<Route>,
}

fn s(offset: u32, value: u8) -> Set {
    Set::Setting { offset, value }
}

/// `(kind, detect, sets)` per row id: the typed form of the spec's `sets` strings (the spec stays the source of the
/// expected numbers and of the id list).
fn setup(id: &str) -> Option<(Kind, u8, Vec<Set>)> {
    let ports = [s(PORT_A_INPUT, 0), s(PORT_B_INPUT, 2)];
    let pbp = s(PIP_MODE, 2);
    let with = |extra: &[Set]| ports.iter().chain(extra).copied().collect::<Vec<_>>();
    Some(match id {
        "usb_no_device" => (Kind::Route, 0, with(&[])),
        "usb_host_A_only" => (Kind::Route, 1, with(&[])),
        "usb_host_B_only" => (Kind::Route, 2, with(&[])),
        "usb_both_hosts_input_on_B" => (Kind::Route, 3, with(&[s(MAIN_INPUT, 2)])),
        "usb_both_hosts_input_unassigned" => (Kind::Route, 3, with(&[s(MAIN_INPUT, 1)])),
        "usb_pbp_follows_main" => (Kind::Route, 3, with(&[pbp, s(MAIN_INPUT, 0)])),
        "usb_select_switch_sub_window" => {
            (Kind::Route, 3, with(&[pbp, Set::Ram { addr: FOLLOWS_SUB, value: 1 }, s(SUB_INPUT, 2)]))
        }
        "usb_select_switch_toggle_pbp_both" => (Kind::ToggleBoth, 3, with(&[pbp, s(SUB_INPUT, 2)])),
        "usb_select_switch_toggle_pip_off" => (Kind::ToggleOff, 3, with(&[])),
        "usb_hotplug_A_to_none" => (Kind::Hotplug, 1, with(&[])),
        "usb_power_state_2" => (Kind::Power, 0, with(&[])),
        "usb_pm_standby_modes" => (Kind::PmStandby, 0, Vec::new()),
        _ => return None,
    })
}

fn bad(why: &str) -> EmuError {
    EmuError::InvalidImage(format!("usb select spec: {why}"))
}

fn bit(v: &Value, key: &str) -> Option<u8> {
    u8::try_from(v.get(key)?.as_u64()?).ok()
}

fn route_of(v: &Value) -> Option<Route> {
    let e = v.get("emulated_expect")?;
    Some(Route {
        bit1: bit(e, "bit1")?,
        bit4: bit(e, "bit4")?,
        pulse: e.get("pulse_on_bit7")?.as_bool()?,
        cache: bit(e, "cache_0x46bb3e")?,
    })
}

fn row(v: &Value) -> Option<Row> {
    let id = v.get("id")?.as_str()?;
    let (kind, detect, sets) = setup(id)?;
    let expect = route_of(v);
    (expect.is_some() == (kind == Kind::Route)).then(|| Row { id: id.to_owned(), kind, detect, sets, expect })
}

/// The 12 rows of the checked-in spec, in spec order.
///
/// # Errors
/// `InvalidImage` if the spec does not parse or a row is not in the expected shape (a test keeps that from happening).
pub fn rows() -> EmuResult<Vec<Row>> {
    let v: Value = serde_json::from_str(EMBEDDED).map_err(|e| bad(&e.to_string()))?;
    let list = v.get("scenarios").and_then(Value::as_array).ok_or_else(|| bad("scenarios"))?;
    list.iter().map(|s| row(s).ok_or_else(|| bad(&format!("row {s}")))).collect()
}

/// One row by id.
///
/// # Errors
/// `InvalidArgument` for an unknown id, or as [`rows`].
pub fn row_by_id(id: &str) -> EmuResult<Row> {
    rows()?.into_iter().find(|r| r.id == id).ok_or_else(|| EmuError::InvalidArgument(format!("unknown USB row {id}")))
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;
    use crate::eeprom::I2cEeprom;
    use crate::gpio_i2c::{SCL, SDA};

    fn port(level: u8) -> (HostDetectPort, Rc<Cell<u8>>) {
        let gpio = Rc::new(RefCell::new(GpioI2c::new(I2cEeprom::default())));
        let level = Rc::new(Cell::new(level));
        (HostDetectPort::new(gpio, Rc::clone(&level)), level)
    }

    #[test]
    fn the_spec_has_the_12_rows() {
        let all = rows().unwrap();
        let ids: Vec<&str> = all.iter().map(|r| r.id.as_str()).collect();
        assert_eq!(ids.len(), 12, "{ids:?}");
        assert_eq!(all.iter().filter(|r| r.kind == Kind::Route).count(), 7);
        assert!(row_by_id("nope").is_err());
    }

    #[test]
    fn detect_bits_merge_into_the_eeprom_byte_and_default_to_nothing() {
        let (mut p, level) = port(0);
        p.write(BASE, 1, u32::from(SCL | SDA)).unwrap(); // both lines released: the idle bus
        let idle = p.read(DETECT_REG, 1).unwrap();
        assert_eq!(idle, u32::from(SCL | SDA), "EEPROM idle reads 0x30 with no host");
        for (l, want) in [(1, 0x31), (2, 0x32), (3, 0x33), (0xF3, 0x33)] {
            level.set(l);
            assert_eq!(p.read(DETECT_REG, 1).unwrap(), want);
        }
        // A wider read carries the byte at its place; the neighbours stay the latch.
        assert_eq!(p.read(DETECT_REG - 1, 2).unwrap() >> 8, 0x33);
        assert_eq!(p.read(BASE, 1).unwrap(), 0x30, "the neighbours stay the latch");
    }
}
