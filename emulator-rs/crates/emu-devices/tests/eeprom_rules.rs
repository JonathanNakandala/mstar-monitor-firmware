//! The EEPROM rules, driven the way the firmware drives the pins: GPIO bytes at
//! 0xA0000840 (output enable), +4 (level), +8 (input), clock on bit 4, data on bit 5, by a small bit-banging master.
//! Device level: no firmware, no dump. The long recorded trace is `golden_eeprom.rs`; these are the readable rules.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_bus::Region;
use emu_core::{EmuError, Width};
use emu_devices::eeprom::{I2cEeprom, SIZE};
use emu_devices::gpio_i2c::{GpioI2c, SCL, SDA};

const OEN: u32 = 0;
const OUT: u32 = 4;
const IN: u32 = 8;

/// START, bytes with acknowledge, STOP, by writing the GPIO bytes as the firmware does.
struct Master {
    port: GpioI2c,
    level: u8,
}

impl Master {
    fn new(slave: I2cEeprom) -> Self {
        let mut port = GpioI2c::new(slave);
        port.write(OEN, Width::Byte, 0).unwrap(); // both outputs enabled, as after reset
        let level = SCL | SDA;
        port.write(OUT, Width::Byte, u32::from(level)).unwrap();
        Self { port, level }
    }

    fn blank() -> Self {
        Self::new(I2cEeprom::default())
    }

    fn with_data(at: usize, bytes: &[u8]) -> Self {
        let mut image = vec![0xFF; SIZE];
        image[at..at + bytes.len()].copy_from_slice(bytes);
        Self::new(I2cEeprom::with_image(&image).unwrap())
    }

    fn pins(&mut self, scl: Option<bool>, sda: Option<bool>) {
        if let Some(v) = scl {
            self.level = self.level & !SCL | if v { SCL } else { 0 };
        }
        if let Some(v) = sda {
            self.level = self.level & !SDA | if v { SDA } else { 0 };
        }
        self.port.write(OUT, Width::Byte, u32::from(self.level)).unwrap();
    }

    fn scl(&mut self, v: bool) {
        self.pins(Some(v), None);
    }

    fn sda_out(&mut self, v: bool) {
        self.pins(None, Some(v));
    }

    fn release_data(&mut self, release: bool) {
        self.port.write(OEN, Width::Byte, if release { u32::from(SDA) } else { 0 }).unwrap();
    }

    fn sda(&mut self) -> u32 {
        self.port.read(IN, Width::Byte).unwrap() >> 5 & 1
    }

    fn start(&mut self) {
        self.sda_out(true);
        self.scl(true);
        self.sda_out(false);
        self.scl(false);
    }

    fn stop(&mut self) {
        self.release_data(false);
        self.sda_out(false);
        self.scl(true);
        self.sda_out(true);
    }

    fn send(&mut self, byte: u8) -> bool {
        for bit in (0..8).rev() {
            self.sda_out(byte >> bit & 1 != 0);
            self.scl(true);
            self.scl(false);
        }
        self.release_data(true);
        self.scl(true);
        let acked = self.sda() == 0;
        self.scl(false);
        self.release_data(false);
        acked
    }

    fn receive(&mut self, last: bool) -> u8 {
        self.release_data(true);
        let mut value = 0u8;
        for _ in 0..8 {
            self.scl(true);
            value = value << 1 | self.sda() as u8;
            self.scl(false);
        }
        self.release_data(false);
        self.sda_out(last); // acknowledge unless last
        self.scl(true);
        self.scl(false);
        value
    }

    /// A whole write transaction, as the driver does it.
    fn write(&mut self, offset: u32, data: &[u8]) -> bool {
        self.start();
        let mut ok = self.send((0xA0 | (offset >> 16 & 1) << 1) as u8) && self.send((offset >> 8) as u8);
        ok = ok && self.send(offset as u8) && data.iter().all(|&b| self.send(b));
        self.stop();
        ok
    }

    /// A whole random read: control byte, address, repeated start, read control byte, `count` bytes.
    fn read(&mut self, offset: u32, count: usize) -> Vec<u8> {
        self.start();
        let block = (offset >> 16 & 1) << 1;
        assert!(self.send((0xA0 | block) as u8));
        assert!(self.send((offset >> 8) as u8) && self.send(offset as u8));
        self.start();
        assert!(self.send((0xA1 | block) as u8));
        let out = (0..count).map(|i| self.receive(i == count - 1)).collect();
        self.stop();
        out
    }

    fn data(&self, at: usize) -> u8 {
        self.port.slave().data()[at]
    }
}

#[test]
fn an_idle_bus_reads_high_on_both_lines() {
    let mut m = Master::blank();
    assert_eq!(m.port.read(IN, Width::Byte).unwrap() & u32::from(SCL | SDA), u32::from(SCL | SDA));
}

#[test]
fn a_written_block_reads_back() {
    let mut m = Master::blank();
    assert!(m.write(0x0C00, &[0x27, 1, 2, 3]));
    assert_eq!(m.read(0x0C00, 4), [0x27, 1, 2, 3]);
    assert_eq!(m.port.slave().writes, [(0x0C00, vec![0x27, 1, 2, 3])]);
    assert_eq!(&m.port.slave().data()[0x0BFF..0x0C05], [0xFF, 0x27, 1, 2, 3, 0xFF]);
}

#[test]
fn the_second_64_kb_is_the_other_control_byte() {
    let mut m = Master::blank();
    assert!(m.write(0x1_0005, &[0x42]));
    assert!(m.data(0x1_0005) == 0x42 && m.data(0x0005) == 0xFF);
    assert_eq!(m.read(0x1_0005, 1), [0x42]);
    assert_eq!(m.read(0x0005, 1), [0xFF]);
}

#[test]
fn a_write_wraps_inside_its_128_byte_page() {
    let mut m = Master::blank();
    m.write(0x007E, &[1, 2, 3, 4]);
    assert!(m.data(0x7E) == 1 && m.data(0x7F) == 2);
    assert!(m.data(0x00) == 3 && m.data(0x01) == 4 && m.data(0x80) == 0xFF);
}

#[test]
fn a_sequential_read_runs_on() {
    let mut m = Master::with_data(0x100, &[0, 1, 2, 3, 4, 5, 6, 7]);
    assert_eq!(m.read(0x100, 8), [0, 1, 2, 3, 4, 5, 6, 7]);
}

#[test]
fn a_foreign_control_byte_is_not_acknowledged() {
    let mut m = Master::blank();
    m.start();
    assert!(!m.send(0x50));
    m.stop();
    assert_eq!(m.port.slave().address_errors, 1);
}

#[test]
fn a_transaction_cut_off_before_the_stop_keeps_what_was_clocked_in() {
    // The model has no write cycle: the byte is stored when clocked in, the stop only records the write.
    let mut m = Master::blank();
    m.start();
    for byte in [0xA0, 0x00, 0x10, 0x99] {
        assert!(m.send(byte));
    }
    assert_eq!(m.data(0x10), 0x99);
    m.stop();
    assert_eq!(m.port.slave().writes, [(0x10, vec![0x99])]);
}

#[test]
fn the_image_size_is_checked() {
    assert!(matches!(I2cEeprom::with_image(&[0; 10]), Err(EmuError::InvalidImage(_))));
    assert!(I2cEeprom::with_image(&vec![0; SIZE]).is_ok());
    assert_eq!(SIZE, 0x2_0000);
}
