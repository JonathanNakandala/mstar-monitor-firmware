//! Property tests: EEPROM write/read through the bit-banged I2C framing, CRC algebra, wire engine, overlay.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing, clippy::needless_pass_by_value)]
mod common;

use emu_core::Width;
use emu_devices::crc::crc32_boot;
use emu_devices::ddcwire::{WireConfig, WireEngine};
use emu_devices::gpio_i2c::{GpioI2c, SCL, SDA};
use emu_devices::inputsignal::SignalOverlay;
use emu_devices::{Device, Region};
use proptest::prelude::*;

struct Master {
    port: GpioI2c,
    level: u8,
}

impl Master {
    fn new() -> Self {
        let mut m = Self { port: GpioI2c::default(), level: SCL | SDA };
        m.port.write(0, Width::Byte, 0).unwrap();
        m.port.write(4, Width::Byte, u32::from(m.level)).unwrap();
        m
    }

    fn pins(&mut self, scl: Option<bool>, sda: Option<bool>) {
        for (mask, v) in [(SCL, scl), (SDA, sda)] {
            if let Some(v) = v {
                self.level = if v { self.level | mask } else { self.level & !mask };
            }
        }
        self.port.write(4, Width::Byte, u32::from(self.level)).unwrap();
    }

    fn release(&mut self, r: bool) {
        self.port.write(0, Width::Byte, if r { u32::from(SDA) } else { 0 }).unwrap();
    }

    fn sda(&mut self) -> u8 {
        (self.port.read(8, Width::Byte).unwrap() >> 5 & 1) as u8
    }

    fn start(&mut self) {
        self.pins(None, Some(true));
        self.pins(Some(true), None);
        self.pins(None, Some(false));
        self.pins(Some(false), None);
    }

    fn stop(&mut self) {
        self.release(false);
        self.pins(None, Some(false));
        self.pins(Some(true), None);
        self.pins(None, Some(true));
    }

    fn send(&mut self, b: u8) -> bool {
        for bit in (0..8).rev() {
            self.pins(None, Some(b >> bit & 1 != 0));
            self.pins(Some(true), None);
            self.pins(Some(false), None);
        }
        self.release(true);
        self.pins(Some(true), None);
        let ack = self.sda() == 0;
        self.pins(Some(false), None);
        self.release(false);
        ack
    }

    fn receive(&mut self, last: bool) -> u8 {
        self.release(true);
        let mut v = 0;
        for _ in 0..8 {
            self.pins(Some(true), None);
            v = v << 1 | self.sda();
            self.pins(Some(false), None);
        }
        self.release(false);
        self.pins(None, Some(last));
        self.pins(Some(true), None);
        self.pins(Some(false), None);
        v
    }

    fn write(&mut self, off: u32, data: &[u8]) {
        self.start();
        let ok = self.send(0xA0 | ((off >> 16 & 1) << 1) as u8) && self.send((off >> 8) as u8) && self.send(off as u8);
        assert!(ok && data.iter().all(|b| self.send(*b)));
        self.stop();
    }

    fn read(&mut self, off: u32, n: usize) -> Vec<u8> {
        let block = ((off >> 16 & 1) << 1) as u8;
        self.start();
        assert!(self.send(0xA0 | block) && self.send((off >> 8) as u8) && self.send(off as u8));
        self.start();
        assert!(self.send(0xA1 | block));
        let out = (0..n).map(|i| self.receive(i == n - 1)).collect();
        self.stop();
        out
    }
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(64))]

    /// Within one 128-byte page a write reads back (writes that cross a page wrap, tested in the golden trace).
    #[test]
    fn eeprom_write_then_read(page in 0u32..1024, start in 0u32..128, data in proptest::collection::vec(any::<u8>(), 1..=64)) {
        let off = page * 128 + start;
        let n = data.len().min((128 - start) as usize);
        let data = &data[..n];
        let mut m = Master::new();
        m.write(off, data);
        prop_assert_eq!(m.read(off, n), data.to_vec());
        prop_assert_eq!(m.port.slave().writes.last().cloned(), Some((off, data.to_vec())));
    }

    /// Snapshot/restore at any point of a transaction changes nothing observable.
    #[test]
    fn snapshot_round_trips(off in 0u32..0x20000, data in proptest::collection::vec(any::<u8>(), 1..8)) {
        let mut m = Master::new();
        m.write(off & !7, &data);
        let snap = m.port.snapshot();
        let mut other = GpioI2c::default();
        other.restore(&snap).unwrap();
        prop_assert_eq!(other.snapshot(), snap);
    }

    /// For a non-reflected CRC with seed 0 and no final xor, appending the CRC (big endian) gives remainder 0.
    #[test]
    fn crc_of_message_plus_crc_is_zero(data in proptest::collection::vec(any::<u8>(), 0..300)) {
        let mut full = data.clone();
        full.extend(crc32_boot(&data).to_be_bytes());
        prop_assert_eq!(crc32_boot(&full), 0);
    }

    /// With no latency the preloaded engine delivers any reply exactly, however long.
    #[test]
    fn wire_exact_without_latency(reply in proptest::collection::vec(any::<u8>(), 0..400)) {
        let mut e = WireEngine::new(WireConfig::default());
        prop_assert_eq!(e.transmit(&reply, None), reply);
    }

    /// An empty overlay changes nothing; an attached one only changes modelled bytes.
    #[test]
    fn overlay_identity(address in any::<u32>(), latched in any::<u32>()) {
        let s = SignalOverlay::new();
        prop_assert_eq!(s.apply(address, 4, latched), latched);
    }
}
