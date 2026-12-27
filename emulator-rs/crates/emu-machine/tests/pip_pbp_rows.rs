//! PIP / PBP rows on the booted firmware. Rust only: the Python scenario port has no such rows.
//! Each row restores the boot snapshot, sets the bytes the spec names, calls the stock `apply_multiwindow_mode` in
//! strict mode and compares with the spec numbers. The three strict stops (0xA0205629, 0xA0205C08,
//! 0xA02E6055) are served by `WindowBankPort`; the 650 ms HPD drop is observed with write watches on the HPD bytes.
//!
//! `#[ignore]`d (one boot of 68 million instructions): `cargo test --release -p emu-machine --test pip_pbp_rows -- --ignored`
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, dead_code)]

mod common;
mod hdmi_support;

use common::{patched_image, stock_image};
use emu_bus::StrictTable;
use emu_core::{Addr, Width};
use emu_devices::Device;
use emu_devices::eeprom::I2cEeprom;
use emu_devices::gpio_i2c::GpioI2c;
use emu_devices::scenario::osd_rows::{Set, run_addr};
use emu_devices::scenario::pip_pbp::{self as pip, Kind, Row, WindowBankPort, at};
use emu_devices::scenario::usb_select::{self as usb, HostDetectPort};

use emu_machine::{
    BOOT_LIMIT, DdcHost, MAIN_LOOP, Machine, Session, WATCH_WRITE, WatchAction, embedded, registers_path,
};
use emu_testkit::skip_unless;
use hdmi_support::word;
use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use std::rc::Rc;

const SETTLE_TICKS: u32 = 2000;
const LIMIT: u64 = 40_000_000;
/// Pending-apply flags word (bit 0x1000 set by the swap) and the PBP fit setting offset [C].
const PENDING: u32 = 0x46_BB54;
const FIT: u32 = 0xCCA;

type Seen = Rc<RefCell<BTreeMap<u32, (u32, u32)>>>;

struct Rig {
    m: Machine,
    level: Rc<Cell<u8>>,
    gpio: Rc<RefCell<GpioI2c>>,
    seen: Seen,
    snapshot: (Vec<u8>, Vec<u8>),
}

/// `profile`: the Dell board profile's table (base plus sidecars, among them the window-bank statistics counter the DDC
/// E9 path reads), else the base table alone.
fn build(image: &[u8], learn: bool, profile: bool) -> (Machine, Rc<Cell<u8>>, Rc<RefCell<GpioI2c>>) {
    let table = if profile {
        embedded("dell-up2718q").unwrap().load_table().unwrap()
    } else {
        StrictTable::load_file(&registers_path().unwrap()).unwrap()
    };
    let mut m = Machine::with_table(image, table, learn).unwrap();
    let gpio = Rc::new(RefCell::new(GpioI2c::new(I2cEeprom::default())));
    let level = Rc::new(Cell::new(0));
    m.add_port(Box::new(HostDetectPort::new(Rc::clone(&gpio), Rc::clone(&level))));
    (m, level, gpio)
}

fn rig(image: &[u8]) -> Rig {
    rig_with(image, true)
}

fn rig_with(image: &[u8], port: bool) -> Rig {
    let (mut m, _, gpio) = build(image, true, port);
    m.run_until(&[MAIN_LOOP], BOOT_LIMIT).unwrap();
    let boot = (m.snapshot(), gpio.borrow().snapshot());
    let (mut m, level, gpio) = build(image, false, port);
    let (window_port, seen) = WindowBankPort::new();
    if port {
        m.add_port(Box::new(window_port));
    }
    m.restore(&boot.0).unwrap();
    gpio.borrow_mut().restore(&boot.1).unwrap();
    let mut session = Session::attach(&mut m, true).unwrap();
    session.run(&mut m, SETTLE_TICKS).unwrap();
    let snapshot = (m.snapshot(), gpio.borrow().snapshot());
    for addr in pip::HPD_BYTES {
        m.add_watch(addr, 1, WATCH_WRITE, WatchAction::Log).unwrap();
    }
    Rig { m, level, gpio, seen, snapshot }
}

impl Rig {
    fn fresh(&mut self) {
        self.m.restore(&self.snapshot.0).unwrap();
        self.gpio.borrow_mut().restore(&self.snapshot.1).unwrap();
        self.level.set(0);
        self.seen.borrow_mut().clear();
        self.m.clear_watch_hits();
    }

    fn s(&self) -> u32 {
        word(&self.m, pip::SETTINGS)
    }

    fn setting(&self, offset: u32) -> u8 {
        self.m.read_memory(self.s() + offset, 1).unwrap()[0]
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

    fn start(&mut self, row: &Row) {
        self.fresh();
        for s in &row.sets {
            self.put(*s);
        }
    }

    fn records(&self) -> [u8; 4] {
        std::array::from_fn(|i| self.byte(pip::RECORDS + pip::RECORD_STRIDE * i as u32))
    }

    /// The row's apply and the numbers the spec gives for it.
    fn apply(&mut self, row: &Row) {
        self.start(row);
        self.call(pip::label::APPLY);
        let want = row.expect;
        if let Some(r) = want.records {
            assert_eq!(self.records(), r, "{}: window records", row.id);
        }
        if let Some(c) = want.count {
            assert_eq!(self.call(pip::label::WINDOW_COUNT), u32::from(c), "{}: window count", row.id);
        }
        if let Some(x) = want.x_low {
            assert_eq!(self.setting(at::X_LOW), x, "{}: window x low byte", row.id);
        }
        if let Some(p) = want.pins {
            assert_eq!(self.reg(pip::PIN_BYTE), p, "{}: pin byte 0x868", row.id);
        }
        self.hpd_ladder(&row.id);
        if want.records != Some([1, 0, 0, 0]) {
            let seen = self.seen.borrow();
            let [a, b, _] = pip::STOPS;
            assert!(seen.get(&a).is_some_and(|&(r, w)| r > 0 && w > 0), "{}: 0x205629 read and written", row.id);
            assert!(seen.get(&b).is_some_and(|&(_, w)| w > 0), "{}: 0x205c08 written", row.id);
        }
        if row.id == "pbp" {
            self.hdr_cleared(row);
        }
    }

    /// PBP with Smart HDR on (the boot default 0xD021) clears bit 15 and sets the status code 0x12; PIP does not.
    fn hdr_cleared(&mut self, row: &Row) {
        assert_eq!(self.setting(at::HDR + 1) & 0x80, 0, "{}: Smart HDR bit 15 cleared", row.id);
        assert_eq!(self.setting(at::HDR_STATUS), 0x12, "{}: HDR status code", row.id);
        let pip = pip::row_by_id("pip_large_top_right").unwrap();
        self.start(&pip);
        let before = self.setting(at::HDR + 1);
        assert_ne!(before & 0x80, 0, "Smart HDR is on after boot");
        self.call(pip::label::APPLY);
        assert_eq!(self.setting(at::HDR + 1), before, "PIP leaves Smart HDR alone unless it is engaged");
    }

    fn word_at(&self, addr: u32) -> u32 {
        word(&self.m, addr)
    }

    /// Video swap in PBP: inputs exchanged, the pending flag set, the GCP window read, the HPD ladder run.
    fn swap(&mut self, row: &Row) {
        self.start(row);
        assert_eq!((self.setting(at::MAIN), self.setting(at::SUB)), (1, 2));
        self.call(pip::label::SWAP);
        assert_eq!((self.setting(at::MAIN), self.setting(at::SUB)), (2, 1), "{}: inputs exchanged", row.id);
        assert_ne!(self.word_at(PENDING) & 0x1000, 0, "{}: 0x46bb54 bit 0x1000", row.id);
        assert_eq!(self.records(), [1, 1, 0, 0], "{}: still two windows", row.id);
        let gcp = self.seen.borrow().get(&pip::STOPS[2]).copied();
        assert_eq!(gcp.map(|(r, _)| r > 0), Some(true), "{}: the HDMI GCP window is read: {gcp:?}", row.id);
        self.hpd_ladder(&row.id);
    }

    /// PBP and both hosts: the apply, then the USB toggle returns 1 and flips the sub-window flag.
    fn usb_two_hosts(&mut self, row: &Row) {
        self.start(row);
        for set in [
            Set::Setting { offset: usb::PORT_A_INPUT, value: 0 },
            Set::Setting { offset: usb::PORT_B_INPUT, value: 2 },
            Set::Setting { offset: usb::SUB_INPUT, value: 2 },
        ] {
            self.put(set);
        }
        self.level.set(3);
        self.call(pip::label::APPLY);
        assert_eq!(self.records(), [1, 1, 0, 0], "{}: PBP applied", row.id);
        assert_eq!(self.byte(usb::FOLLOWS_SUB), 0);
        assert_eq!(self.call(usb::label::TOGGLE), 1, "{}: the Select Switch is enabled", row.id);
        assert_eq!(self.byte(usb::FOLLOWS_SUB), 1, "{}: toggle flips 0x46e0e1", row.id);
    }

    /// DDC E9 = 0x24 from off: mode 2, size 2, fit 1, applied once; E9 reads back 0x24 (and 0x00 from off).
    fn ddc_e9_set(&mut self, row: &Row) {
        self.start(row);
        assert_eq!(self.setting(at::MODE), 0);
        let get = |m: &mut Machine| {
            let reply = DdcHost::new(m, &[]).get_vcp(0xE9, 0).unwrap();
            let r = reply.reply;
            println!("{}: get reply {r:02x?}", row.id);
            assert!(r.len() >= 3, "{}: reply {r:02x?}", row.id);
            r[r.len() - 2]
        };
        assert_eq!(get(&mut self.m), 0, "{}: E9 reads 0 with PIP off", row.id);
        let reply = DdcHost::new(&mut self.m, &[]).set_vcp(0xE9, 0x24, 0).unwrap();
        println!("{}: set reply {:02x?} ended {}", row.id, reply.reply, reply.ended);
        let got = (self.setting(at::MODE), self.setting(at::SIZE), self.setting(FIT));
        assert_eq!(got, (2, 2, 1), "{}: mode, size, fit", row.id);
        assert_eq!(self.records(), [1, 1, 0, 0], "{}: applied", row.id);
        assert_eq!(get(&mut self.m), 0x24, "{}: E9 reads 0x24", row.id);
    }

    /// Every apply drops hot-plug on HDMI 1 and 2 and puts it back: each HPD byte is written and ends as it began.
    fn hpd_ladder(&mut self, id: &str) {
        let hits = self.m.watch_hits();
        for addr in pip::HPD_BYTES {
            let v: Vec<u8> = hits.iter().filter(|h| h.addr == addr).map(|h| h.value.unwrap() as u8).collect();
            assert!(v.len() >= 2, "{id}: HPD byte {addr:#x} written down and up: {v:02x?}");
            assert_ne!(v[0], *v.last().unwrap(), "{id}: dropped first, restored last: {v:02x?}");
        }
    }
}

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn pip_pbp_rows_reproduce_the_53b_report() {
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let mut r = rig(&image);
    let rows = pip::rows().unwrap();
    assert_eq!(rows.len(), 7);
    for row in &rows {
        match row.kind {
            Kind::Apply => r.apply(row),
            Kind::Swap => r.swap(row),
            Kind::UsbTwoHosts => r.usb_two_hosts(row),
            Kind::DdcE9Set => r.ddc_e9_set(row),
        }
        println!("ok {}", row.id);
    }
}

#[test]
#[ignore = "boots 68 million instructions; run in release"]
fn without_the_window_bank_port_strict_mode_stops() {
    let stock = skip_unless!(stock_image());
    let image = skip_unless!(patched_image(&stock));
    let mut r = rig_with(&image, false);
    let row = pip::row_by_id("pbp").unwrap();
    r.start(&row);
    let err = r.m.call(run_addr(pip::label::APPLY), &[], &[], LIMIT).expect_err("strict stop");
    let text = err.to_string().to_lowercase();
    // The apply reaches 0xA0205C08 first (the swap path adds 0xA0205629 and 0xA02E6055).
    assert!(text.contains("unknown register 0xa0205c08"), "stops at the first unlisted byte: {text}");
}
