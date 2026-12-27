//! The HDMI DDC pad model driven by hand, the way the firmware's bit-bang master drives it (`0x27ff82`,
//! `0x27ff05`, `0x27febc`): clock on bit 3, data on bit 4 of the pad bytes, the SDA input at bit 4 of `0xA0000904`.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_bus::MmioPort;
use emu_devices::hdmi_edid::{HDR, HdmiEdid, PBP, SDR};
use std::cell::Cell;
use std::rc::Rc;

const SCL: u8 = 0x08;
const SDA: u8 = 0x10;

struct Master {
    pads: HdmiEdid,
    base: u32,
    levels: u8,
    oen: Rc<Cell<u8>>,
}

impl Master {
    fn new(port: usize) -> Self {
        let oen = Rc::new(Cell::new(0u8));
        let mut pads = HdmiEdid::new();
        let o = Rc::clone(&oen);
        pads.set_select_source(Box::new(move || o.get()));
        let mut m = Self { pads, base: 0xA000_0900 + 8 * port as u32, levels: 0, oen };
        m.set(SCL | SDA);
        m
    }

    /// Both pad bytes get the same value, as the firmware writes them.
    fn set(&mut self, levels: u8) {
        self.levels = levels;
        for at in [self.base, self.base + 1] {
            self.pads.write(at, 1, u32::from(levels)).unwrap();
        }
    }

    fn sda(&mut self) -> bool {
        self.pads.read(self.base + 4, 1).unwrap() & u32::from(SDA) != 0
    }

    fn start(&mut self) {
        self.set(SCL | SDA);
        self.set(SCL);
        self.set(0);
    }

    fn stop(&mut self) {
        self.set(0);
        self.set(SCL);
        self.set(SCL | SDA);
    }

    fn bit(&mut self, one: bool) {
        let d = if one { SDA } else { 0 };
        self.set(d);
        self.set(d | SCL);
        self.set(d);
    }

    /// Sends a byte, returns true if the part acknowledged.
    fn send(&mut self, byte: u8) -> bool {
        (0..8).for_each(|i| self.bit(byte << i & 0x80 != 0));
        self.set(SDA);
        self.set(SDA | SCL);
        let ack = !self.sda();
        self.set(SDA);
        ack
    }

    fn recv(&mut self, ack: bool) -> u8 {
        self.set(SDA);
        let mut b = 0;
        for _ in 0..8 {
            self.set(SDA | SCL);
            b = b << 1 | u8::from(self.sda());
            self.set(SDA);
        }
        self.bit(!ack);
        b
    }
}

#[test]
fn a_page_is_written_and_read_back_on_the_selected_bank() {
    let mut m = Master::new(0);
    m.start();
    assert!(m.send(0xA0) && m.send(0x08));
    (1..=8u8).for_each(|b| assert!(m.send(b)));
    m.stop();
    m.start();
    assert!(!m.send(0xA0), "busy in the write cycle: the address is not acknowledged");
    m.stop();
    m.start();
    assert!(!m.send(0xA0));
    m.stop();
    m.start();
    assert!(m.send(0xA0) && m.send(0x08));
    m.start();
    assert!(m.send(0xA1));
    let got: Vec<u8> = (0..9).map(|i| m.recv(i < 8)).collect();
    m.stop();
    assert_eq!(got, [1, 2, 3, 4, 5, 6, 7, 8, 0xFF]);
    assert_eq!(m.pads.part(0, HDR).borrow().data()[8..16], [1, 2, 3, 4, 5, 6, 7, 8]);
    assert!(m.pads.part(0, SDR).borrow().data().iter().all(|b| *b == 0xFF), "the other banks saw nothing");
    assert!(m.pads.part(1, HDR).borrow().writes.is_empty(), "nor the other port");
}

#[test]
fn the_select_bits_choose_the_bank_and_both_high_selects_no_part() {
    let mut m = Master::new(1);
    let write = |m: &mut Master, v: u8| {
        m.start();
        let ok = m.send(0xA0) && m.send(0) && m.send(v);
        m.stop();
        ok
    };
    // HDMI 2 uses 0xA0000840 bit 3 and 0xA0000868 bit 1
    assert_eq!(m.pads.bank_of(1), Some(HDR));
    assert!(write(&mut m, 1));
    m.oen.set(0x08);
    assert_eq!(m.pads.bank_of(1), Some(SDR));
    assert!(write(&mut m, 2));
    m.oen.set(0);
    m.pads.write(0xA000_0868, 1, 0x02).unwrap();
    assert_eq!(m.pads.bank_of(1), Some(PBP));
    assert!(write(&mut m, 3));
    m.oen.set(0x08);
    assert_eq!(m.pads.bank_of(1), None);
    m.start();
    assert!(!m.send(0xA0), "no part is selected");
    assert_eq!([HDR, SDR, PBP].map(|b| m.pads.part(1, b).borrow().data()[0]), [1, 2, 3]);
    // port 0 reads its own bits (0x840 bit 2, 0x868 bit 0), both clear here
    assert_eq!(m.pads.bank_of(0), Some(HDR));
}

#[test]
fn the_gate_override_and_the_enable_window() {
    let mut p = HdmiEdid::new();
    assert_eq!(p.read(0xA000_0904, 1).unwrap() & 1, 0, "cable-detect bit 0 stays 0 by default");
    assert_eq!(p.read(0xA000_090C, 1).unwrap() & 0x18, 0x18, "released lines read high");
    p.set_no_cable(true);
    assert_eq!([0xA000_0904u32, 0xA000_090C].map(|a| p.read(a, 1).unwrap() & 1), [1, 1]);
    p.write(0xA000_0858, 1, 8).unwrap();
    p.write(0xA000_085C, 1, 0).unwrap();
    p.write(0xA000_0858, 1, 0).unwrap();
    assert_eq!(p.window_opens, 1);
    assert!(p.owns(0xA000_0901) && !p.owns(0xA000_0902) && !p.owns(0xA000_0840));
    assert!(p.read(0xA000_0904, 4).is_err());
}
