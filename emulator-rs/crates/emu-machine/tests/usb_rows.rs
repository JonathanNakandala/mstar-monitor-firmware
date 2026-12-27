//! USB select and host-detect rows on the booted firmware. Rust only: the Python scenario port has
//! no such rows. The machine has no attached EEPROM: it gets `HostDetectPort` over its own EEPROM port, so detect bits
//! 0 and 1 of GPIO 0x424 can be served next to the EEPROM bits 4 and 5. Each row restores the boot snapshot, serves a
//! detect level, sets the bytes the spec names, calls the stock route in strict mode and compares with the spec values.
//!
//! `#[ignore]`d (one boot of 68 million instructions): `cargo test --release -p emu-machine --test usb_rows -- --ignored`
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, dead_code)]

mod common;
mod hdmi_support;

use common::{patched_image, stock_image};
use emu_bus::StrictTable;
use emu_core::{Addr, Width};
use emu_devices::Device;
use emu_devices::eeprom::I2cEeprom;
use emu_devices::gpio_i2c::GpioI2c;
use emu_devices::scenario::osd_rows::{SETTINGS_PTR, run_addr};
use emu_devices::scenario::usb_select::{self as usb, HostDetectPort, Kind, Route, Set};
use emu_i8051::pm::{BOOT, Pm};
use emu_machine::{BOOT_LIMIT, MAIN_LOOP, Machine, Session, WATCH_WRITE, WatchAction, digest, registers_path};
use emu_testkit::skip_unless;
use hdmi_support::word;
use std::cell::{Cell, RefCell};
use std::rc::Rc;

const SETTLE_TICKS: u32 = 2000;
const LIMIT: u64 = 20_000_000;
/// `0x42c` after the stock boot and 2000 ticks: bits 0, 2, 4, 5.
const LATCH_BOOT: u8 = 0x35;

struct Rig {
    m: Machine,
    level: Rc<Cell<u8>>,
    gpio: Rc<RefCell<GpioI2c>>,
    snapshot: (Vec<u8>, Vec<u8>),
}

/// A machine with its own EEPROM port wrapped by the detect port (in place of `attach_eeprom`).
fn build(image: &[u8], learn: bool) -> (Machine, Rc<Cell<u8>>, Rc<RefCell<GpioI2c>>) {
    let table = StrictTable::load_file(&registers_path().unwrap()).unwrap();
    let mut m = Machine::with_table(image, table, learn).unwrap();
    let gpio = Rc::new(RefCell::new(GpioI2c::new(I2cEeprom::default())));
    let level = Rc::new(Cell::new(0));
    m.add_port(Box::new(HostDetectPort::new(Rc::clone(&gpio), Rc::clone(&level))));
    (m, level, gpio)
}

fn rig(image: &[u8]) -> Rig {
    let (mut m, _, gpio) = build(image, true);
    m.run_until(&[MAIN_LOOP], BOOT_LIMIT).unwrap();
    let boot = (m.snapshot(), gpio.borrow().snapshot());
    let (mut m, level, gpio) = build(image, false);
    m.restore(&boot.0).unwrap();
    gpio.borrow_mut().restore(&boot.1).unwrap();
    let mut session = Session::attach(&mut m, true).unwrap();
    session.run(&mut m, SETTLE_TICKS).unwrap();
    let snapshot = (m.snapshot(), gpio.borrow().snapshot());
    m.add_watch(usb::SELECT_REG, 1, WATCH_WRITE, WatchAction::Log).unwrap();
    Rig { m, level, gpio, snapshot }
}

impl Rig {
    fn fresh(&mut self) {
        self.m.restore(&self.snapshot.0).unwrap();
        self.gpio.borrow_mut().restore(&self.snapshot.1).unwrap();
        self.level.set(0);
        self.m.clear_watch_hits();
    }

    fn s(&self) -> u32 {
        word(&self.m, SETTINGS_PTR)
    }

    fn put(&mut self, set: Set) {
        let (addr, value) = match set {
            Set::Setting { offset, value } => (self.s() + offset, value),
            Set::Ram { addr, value } => (addr, value),
        };
        self.m.write_memory(addr, &[value]).unwrap();
    }

    fn byte(&self, addr: u32) -> u8 {
        self.m.read_memory(addr, 1).unwrap()[0]
    }

    fn reg(&mut self, addr: u32) -> u8 {
        self.m.map.read(Addr::new(addr), Width::Byte).unwrap() as u8
    }

    /// Calls a stock function by listing label; returns r3.
    fn call(&mut self, label: u32) -> u32 {
        let saved = self.m.cpu.r;
        let pc = self.m.call(run_addr(label), &[], &[], LIMIT).unwrap();
        assert_eq!(pc, Machine::CALL_RETURN, "label {label:#x} stopped at {pc:#x}");
        let result = self.m.cpu.r[3];
        self.m.cpu.r = saved;
        result
    }

    /// Values stored to 0x42c since the last clear.
    fn stores(&self) -> Vec<u8> {
        self.m.watch_hits().iter().map(|h| h.value.unwrap() as u8).collect()
    }

    /// A fresh state with the row's bytes and detect level.
    fn start(&mut self, row: &usb::Row) {
        self.fresh();
        for s in &row.sets {
            self.put(*s);
        }
        self.level.set(row.detect);
    }

    /// Bit 7 driven low and back high among the stores: the reset or VBUS pulse around `delay(15)`.
    fn pulse(&self) -> bool {
        let s = self.stores();
        s.windows(2).any(|w| w[0] & 0x80 == 0 && w[1] & 0x80 != 0) && s.iter().any(|v| v & 0x80 == 0)
    }

    fn route(&mut self, row: &usb::Row, want: Route) {
        self.start(row);
        assert_eq!(self.reg(usb::SELECT_REG), LATCH_BOOT, "{}: boot latch", row.id);
        assert_eq!(self.reg(usb::DETECT_REG) & 3, row.detect, "{}: detect bits served", row.id);
        self.call(usb::label::ROUTE);
        let latch = self.reg(usb::SELECT_REG);
        let got =
            Route { bit1: latch >> 1 & 1, bit4: latch >> 4 & 1, pulse: self.pulse(), cache: self.byte(usb::CACHE) };
        assert_eq!(got, want, "{}: latch {latch:#04x}, stores {:02x?}", row.id, self.stores());
        assert_eq!(latch & 0x25, 0x25, "{}: power bits untouched", row.id);
    }

    /// The toggle with PBP and both hosts returns 1 and flips the sub flag; `0x279079` (toggle plus re-route, the OSD
    /// row and DDC `E7=FF00` entry) then routes by the sub input.
    fn toggle_both(&mut self, row: &usb::Row) {
        self.start(row);
        assert_eq!(self.byte(usb::FOLLOWS_SUB), 0);
        assert_eq!(self.call(usb::label::TOGGLE), 1, "{}: toggle returns 1", row.id);
        assert_eq!(self.byte(usb::FOLLOWS_SUB), 1, "{}: sub flag flips", row.id);
        self.start(row);
        self.call(usb::label::REROUTE);
        assert_eq!(self.byte(usb::FOLLOWS_SUB), 1, "{}: the combined entry flips it too", row.id);
        let latch = self.reg(usb::SELECT_REG);
        // Sub input 2 is assigned to port B: bit 1 low, switch enabled, cache 2.
        assert_eq!(
            (latch >> 1 & 1, latch >> 4 & 1, self.byte(usb::CACHE)),
            (0, 0, 2),
            "{}: latch {latch:#04x}",
            row.id
        );
    }

    /// PIP off with both hosts, or PBP with one host (either): returns 0 and nothing changes.
    fn toggle_off(&mut self, row: &usb::Row) {
        let pbp = Set::Setting { offset: usb::PIP_MODE, value: 2 };
        for (pip, detect) in [(None, 3), (Some(pbp), 1), (Some(pbp), 2)] {
            self.start(row);
            if let Some(s) = pip {
                self.put(s);
            }
            self.level.set(detect);
            assert_eq!(self.call(usb::label::TOGGLE), 0, "{}: detect {detect}", row.id);
            assert_eq!((self.byte(usb::FOLLOWS_SUB), self.reg(usb::SELECT_REG)), (0, LATCH_BOOT), "{}", row.id);
        }
    }

    /// Host A routed, then the cable is pulled: the poll sees the change and routes "none"; bit 1 stays, no pulse.
    fn hotplug(&mut self, row: &usb::Row) {
        self.start(row);
        self.call(usb::label::POLL);
        assert_eq!(
            (self.reg(usb::SELECT_REG), self.byte(usb::CACHE)),
            (0xA7, 1),
            "A routed: bit 1 set, bit 4 clear, bit 7 high again after its pulse"
        );
        assert!(self.pulse(), "routing A pulses bit 7");
        self.m.clear_watch_hits();
        self.level.set(0);
        self.call(usb::label::POLL);
        let latch = self.reg(usb::SELECT_REG);
        assert_eq!((latch >> 1 & 1, latch >> 4 & 1, self.byte(usb::CACHE)), (1, 1, 0), "none: latch {latch:#04x}");
        assert!(!self.pulse(), "no pulse: {:02x?}", self.stores());
    }

    /// State 2 drives bits 5 and 2 low once; leaving it drives them high once.
    fn power(&mut self, row: &usb::Row) {
        self.start(row);
        let state = |r: &mut Self, v: u8| r.m.write_memory(usb::POWER_STATE, &u32::from(v).to_le_bytes()).unwrap();
        assert_eq!(self.byte(usb::POWER_LATCH), 1);
        state(self, 2);
        self.call(usb::label::POWER);
        assert_eq!((self.reg(usb::SELECT_REG) & 0x24, self.byte(usb::POWER_LATCH)), (0, 0), "off");
        let writes = self.stores().len();
        self.call(usb::label::POWER);
        assert_eq!(self.stores().len(), writes, "acts only on a change");
        state(self, 0);
        self.call(usb::label::POWER);
        assert_eq!((self.reg(usb::SELECT_REG), self.byte(usb::POWER_LATCH)), (LATCH_BOOT, 1), "high again");
    }
}

/// PM `0x6fba` called directly on the 8051 model: `(mode, detect 0x424, 5560, 0x42c before) -> 0x42c after` [C run].
fn pm_standby(flash: &[u8]) {
    const RETURN: u16 = 0xFFF0;
    // Mode 1 with a host: the pins are switched on; without one they stay on only with 5560 bit 1; mode 2: always off;
    // mode 0 does nothing.
    let cases: [(u8, u8, u8, u8, u8); 8] = [
        (0, 3, 0, 0x00, 0x00),
        (0, 0, 0, 0xFF, 0xFF),
        (1, 1, 0, 0x00, 0xA4),
        (1, 3, 0, 0x00, 0xA4),
        (1, 0, 0, 0xFF, 0xDB),
        (1, 0, 2, 0xFF, 0xFF),
        (2, 3, 0, 0xFF, 0xDB),
        (2, 0, 2, 0xFF, 0xDB),
    ];
    for (mode, detect, flag, before, after) in cases {
        let mut pm = Pm::new(flash).unwrap();
        pm.boot(BOOT).unwrap();
        for (addr, v) in [(0x5535, mode), (0x0424, detect), (0x5560, flag), (0x042C, before)] {
            pm.poke(addr, v).unwrap();
        }
        let sp = pm.core.sfr[1];
        pm.core.iram[usize::from(sp) + 1] = RETURN as u8;
        pm.core.iram[usize::from(sp) + 2] = (RETURN >> 8) as u8;
        pm.core.sfr[1] = sp + 2;
        pm.core.pc = 0x6FBA;
        pm.core.run_until(2_000_000, &[RETURN]).unwrap();
        assert_eq!(pm.core.pc, RETURN, "mode {mode}: 0x6fba returned");
        println!("pm mode {mode} detect {detect} 5560 {flag} pins {before:#04x} -> {:#04x}", pm.peek(0x042C).unwrap());
        assert_eq!(pm.peek(0x042C).unwrap(), after, "mode {mode} detect {detect} 5560 {flag} pins {before:#04x}");
    }
}

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn usb_rows_reproduce_the_53a_report() {
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let mut r = rig(&image);
    assert_eq!(r.reg(usb::SELECT_REG), LATCH_BOOT);
    assert_eq!(r.reg(usb::ENABLE_REG), 0);
    let rows = usb::rows().unwrap();
    assert_eq!(rows.len(), 12);
    for row in &rows {
        match (row.kind, row.expect) {
            (Kind::Route, Some(want)) => r.route(row, want),
            (Kind::ToggleBoth, _) => r.toggle_both(row),
            (Kind::ToggleOff, _) => r.toggle_off(row),
            (Kind::Hotplug, _) => r.hotplug(row),
            (Kind::Power, _) => r.power(row),
            (Kind::PmStandby, _) => pm_standby(&stock),
            (Kind::Route, None) => panic!("{}: route row without numbers", row.id),
        }
        println!("ok {}", row.id);
    }
    let used = r.m.registers_used();
    // 0x424 is served by the port (not in the register log).
    for reg in [usb::SELECT_REG, usb::ENABLE_REG, 0xA020_3034] {
        assert!(used.contains_key(&reg), "{reg:#x} touched");
    }
}

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn the_detect_port_leaves_the_boot_state_alone() {
    // With the level at 0 the machine boots to the same state as the stock one (the gates of pin the stock hashes).
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let (mut a, _, _) = build(&image, true);
    a.run_until(&[MAIN_LOOP], BOOT_LIMIT).unwrap();
    let b = hdmi_support::boot(&image, None);
    let mut c = hdmi_support::machine(&image, false, &b.eeprom);
    c.restore(&b.snapshot).unwrap();
    assert_eq!(digest(&a.state_fields()), digest(&c.state_fields()), "boot state with the detect port at 0");
}
