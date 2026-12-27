//! The simulated I2C master, the pin-level bus, PWM and the SAR ADC. Offline: nothing leaves the process.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_core::Width::{Byte, Half, Word};
use emu_devices::gpio_i2c::{SCL, SDA};
use emu_devices::i2c_bus::{BusEvent, I2cBus};
use emu_devices::i2c_master::{BASE, I2cMaster, ctrl, status};
use emu_devices::i2c_pins::GpioBus;
use emu_devices::i2c_slaves::{AckSlave, I2cSlave, NackAfter, RegSlave};
use emu_devices::pwm::{self, Pwm};
use emu_devices::sar_adc::SarAdc;
use emu_devices::{Device, Region};

fn master() -> I2cMaster {
    let mut bus = I2cBus::new();
    bus.attach(Box::new(RegSlave::new(0x50)));
    bus.attach(Box::new(AckSlave::new(0x37, 0xA5)));
    bus.attach(Box::new(NackAfter::new(0x20, 1)));
    I2cMaster::new(BASE, bus, 2)
}

fn cmd(m: &mut I2cMaster, c: u32, data: Option<u32>) -> u32 {
    if let Some(d) = data {
        m.write(4, Word, d).unwrap();
    }
    m.write(0, Word, c).unwrap();
    let mut reads = 0;
    while m.read(8, Word).unwrap() & status::BUSY != 0 {
        reads += 1;
        assert!(reads < 10, "BUSY never dropped");
    }
    m.read(8, Word).unwrap()
}

#[test]
fn write_is_acked_and_reaches_the_slave() {
    let mut m = master();
    assert_ne!(cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0x6E)) & status::DONE, 0);
    let s = cmd(&mut m, ctrl::WRITE, Some(0x11));
    assert_eq!(s & (status::DONE | status::NACK | status::ERR), status::DONE);
    cmd(&mut m, ctrl::STOP, None);
    assert_eq!(m.read(8, Word).unwrap() & status::ACTIVE, 0);
    let log = &m.bus().log;
    assert_eq!(log[0], BusEvent::Start);
    assert_eq!(log[1], BusEvent::Address { addr: 0x37, read: false, ack: true });
    assert_eq!(log[2], BusEvent::Write { byte: 0x11, ack: true });
    assert_eq!(*log.last().unwrap(), BusEvent::Stop);
}

#[test]
fn busy_holds_for_the_latency_then_done() {
    let mut m = master();
    m.write(4, Word, 0x6E).unwrap();
    m.write(0, Word, ctrl::START | ctrl::WRITE).unwrap();
    let polls: Vec<u32> = (0..3).map(|_| m.read(8, Word).unwrap() & (status::BUSY | status::DONE)).collect();
    assert_eq!(polls, [status::BUSY | status::DONE, status::BUSY | status::DONE, status::DONE]);
}

#[test]
fn nack_on_a_missing_address_and_on_cut_off_data() {
    let mut m = master();
    assert_ne!(cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0x80)) & status::NACK, 0, "nobody at 0x40");
    cmd(&mut m, ctrl::STOP, None);
    cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0x40));
    assert_eq!(cmd(&mut m, ctrl::WRITE, Some(1)) & status::NACK, 0, "first byte accepted");
    assert_ne!(cmd(&mut m, ctrl::WRITE, Some(2)) & status::NACK, 0, "second byte refused");
    m.write(8, Word, status::NACK).unwrap();
    assert_eq!(m.read(8, Word).unwrap() & status::NACK, 0, "write 1 clears");
}

#[test]
fn repeated_start_reads_back_through_the_pointer() {
    let mut m = master();
    cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0xA0));
    cmd(&mut m, ctrl::WRITE, Some(0x10));
    cmd(&mut m, ctrl::WRITE, Some(0xDE));
    cmd(&mut m, ctrl::WRITE, Some(0xAD));
    cmd(&mut m, ctrl::STOP, None);
    cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0xA0));
    cmd(&mut m, ctrl::WRITE, Some(0x10));
    cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0xA1));
    cmd(&mut m, ctrl::READ, None);
    assert_eq!(m.read(4, Word).unwrap(), 0xDE);
    cmd(&mut m, ctrl::READ | ctrl::NACK | ctrl::STOP, None);
    assert_eq!(m.read(4, Word).unwrap(), 0xAD);
    assert!(m.bus().log.contains(&BusEvent::RepeatedStart));
}

#[test]
fn sequence_errors_set_err_until_reset() {
    let mut m = master();
    let s = cmd(&mut m, ctrl::WRITE, Some(1));
    assert_ne!(s & status::ERR, 0, "data without a start");
    assert_eq!(s >> 8 & 0xF, 0xF);
    assert_ne!(cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0x6E)) & status::ERR, 0, "sticky");
    cmd(&mut m, ctrl::RESET, None);
    assert_eq!(m.read(8, Word).unwrap() & status::ERR, 0);
    assert_ne!(cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0x6E)) & status::DONE, 0);
}

#[test]
fn injected_timeout_and_error() {
    let mut m = master();
    m.inject_timeout(1);
    let s = cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0x6E));
    assert_eq!(s & (status::TIMEOUT | status::DONE), status::TIMEOUT);
    assert!(m.bus().log.is_empty(), "a timed-out command never reached the bus");
    assert_ne!(cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0x6E)) & status::DONE, 0, "next one works");
    m.inject_error(1);
    assert_ne!(cmd(&mut m, ctrl::STOP, None) & status::ERR, 0);
}

#[test]
fn master_snapshot_round_trips_and_rejects_garbage() {
    let mut m = master();
    cmd(&mut m, ctrl::START | ctrl::WRITE, Some(0xA0));
    cmd(&mut m, ctrl::WRITE, Some(0x05));
    cmd(&mut m, ctrl::WRITE, Some(0x77));
    let snap = m.snapshot();
    let mut other = master();
    other.restore(&snap).unwrap();
    assert_eq!(other.snapshot(), snap);
    assert!(other.restore(&snap[..snap.len() - 1]).is_err());
    assert!(I2cMaster::new(BASE, I2cBus::new(), 0).restore(&snap).is_err(), "different slave count");
}

#[test]
fn register_widths_and_bounds() {
    let mut m = master();
    m.write(4, Byte, 0x1AB).unwrap();
    assert_eq!(m.read(4, Half).unwrap(), 0xAB);
    m.write(0xC, Word, 0x1234).unwrap();
    assert_eq!(m.read(0xD, Byte).unwrap(), 0x12);
    assert!(m.read(0x10, Byte).is_err());
}

fn pwm_block() -> Pwm {
    Pwm::new(pwm::BASE, 4)
}

#[test]
fn pwm_registers_read_back_and_publish_state() {
    let mut p = pwm_block();
    p.write(0x10, Word, 1000).unwrap();
    p.write(0x14, Word, 250).unwrap();
    p.write(0x18, Word, pwm::ctrl::ENABLE).unwrap();
    p.write(0x1C, Half, 0x1FFFF).unwrap();
    assert_eq!([p.read(0x10, Word).unwrap(), p.read(0x14, Word).unwrap(), p.read(0x18, Word).unwrap()], [1000, 250, 1]);
    assert_eq!(p.read(0x1C, Word).unwrap(), 0xFFFF, "16-bit divider");
    let c = p.channel(1).unwrap();
    assert!(c.enabled());
    assert!((c.duty_fraction() - 0.25).abs() < 1e-9);
    assert!(p.channel(0).unwrap().duty_fraction().abs() < 1e-12);
    p.write(0x18, Word, 3).unwrap();
    assert!((p.channel(1).unwrap().duty_fraction() - 0.75).abs() < 1e-9, "inverted");
    p.write(0x14, Word, 5000).unwrap();
    assert!(
        (p.channel(1).unwrap().duty_fraction() - 0.0).abs() < 1e-9,
        "duty above period clamps to full, inverted to 0"
    );
    assert!(p.channel(4).is_none());
    assert!(p.read(0x40, Byte).is_err());
}

#[test]
fn pwm_snapshot_round_trips() {
    let mut p = pwm_block();
    p.write(0, Word, 77).unwrap();
    let snap = p.snapshot();
    let mut q = pwm_block();
    q.restore(&snap).unwrap();
    assert_eq!(q.channel(0).unwrap().period, 77);
    assert!(Pwm::new(pwm::BASE, 2).restore(&snap).is_err());
}

#[test]
fn sar_adc_serves_configured_values_per_slot() {
    let mut a = SarAdc::default();
    assert!(a.set_channel(8, 0x9A), "channel 8 is slot 10");
    assert!(a.set_channel(9, 0xFFFF));
    assert!(a.set_channel(3, 5));
    assert!(!a.set_channel(14, 1), "slot 16 does not exist");
    assert_eq!(a.read(0x28, Half).unwrap(), 0x9A, "0xA0007468");
    assert_eq!(a.read(0x2C, Half).unwrap(), 0x3FF, "clamped to 10 bits, 0xA000746C");
    assert_eq!(a.read(0x0C, Byte).unwrap(), 5);
    assert_eq!(a.read(0x2A, Half).unwrap(), 0, "between slots");
    a.write(0x8D, Byte, 0x10).unwrap();
    assert_eq!(a.read(0x8D, Byte).unwrap(), 0x10, "control byte reads back");
    let snap = a.snapshot();
    let mut b = SarAdc::default();
    b.restore(&snap).unwrap();
    assert_eq!((b.read(0x28, Half).unwrap(), b.ctrl()), (0x9A, 0x10));
    assert!(b.restore(&snap[1..]).is_err());
}

/// A bit-banging master over the GPIO bytes, as the firmware's `hwi2c.c` does: output enable at +0, level at +4.
struct Pins(GpioBus);

impl Pins {
    fn new(bus: I2cBus) -> Self {
        let mut p = Pins(GpioBus::new(bus));
        p.set(1, 1);
        p
    }
    fn set(&mut self, scl: u8, sda: u8) {
        // Output enabled (bit clear) for a low line, released (bit set) for a high one, level register follows.
        let oen = if scl == 1 { SCL } else { 0 } | if sda == 1 { SDA } else { 0 };
        let level = if scl == 1 { SCL } else { 0 } | if sda == 1 { SDA } else { 0 };
        self.0.write(0, Byte, u32::from(oen)).unwrap();
        self.0.write(4, Byte, u32::from(level)).unwrap();
    }
    fn sda_in(&mut self) -> u8 {
        u8::from(self.0.read(8, Byte).unwrap() & u32::from(SDA) != 0)
    }
    fn start(&mut self) {
        self.set(1, 1);
        self.set(1, 0);
        self.set(0, 0);
    }
    fn stop(&mut self) {
        self.set(0, 0);
        self.set(1, 0);
        self.set(1, 1);
    }
    fn send(&mut self, byte: u8) -> bool {
        for i in (0..8).rev() {
            let b = byte >> i & 1;
            self.set(0, b);
            self.set(1, b);
            self.set(0, b);
        }
        self.set(0, 1);
        self.set(1, 1);
        let ack = self.sda_in() == 0;
        self.set(0, 1);
        ack
    }
    fn recv(&mut self, ack: bool) -> u8 {
        let mut v = 0;
        self.set(0, 1);
        for _ in 0..8 {
            self.set(1, 1);
            v = v << 1 | self.sda_in();
            self.set(0, 1);
        }
        let a = u8::from(!ack);
        self.set(0, a);
        self.set(1, a);
        self.set(0, a);
        self.set(0, 1);
        v
    }
}

#[test]
fn pin_level_bus_acks_nacks_and_reads() {
    let mut bus = I2cBus::new();
    bus.attach(Box::new(RegSlave::new(0x50)));
    bus.attach(Box::new(NackAfter::new(0x20, 1)));
    let mut p = Pins::new(bus);
    p.start();
    assert!(p.send(0xA0));
    assert!(p.send(0x08));
    assert!(p.send(0x5A));
    assert!(p.send(0x5B));
    p.stop();
    p.start();
    assert!(p.send(0xA0));
    assert!(p.send(0x08));
    p.start();
    assert!(p.send(0xA1));
    assert_eq!(p.recv(true), 0x5A);
    assert_eq!(p.recv(false), 0x5B);
    p.stop();
    p.start();
    assert!(!p.send(0x90), "nobody at 0x48");
    p.stop();
    p.start();
    assert!(p.send(0x40));
    assert!(p.send(1));
    assert!(!p.send(2), "cut off after one byte");
    p.stop();
    let log = &p.0.bus().log;
    assert_eq!(log.iter().filter(|e| matches!(e, BusEvent::RepeatedStart)).count(), 1);
    assert_eq!(log.iter().filter(|e| matches!(e, BusEvent::Stop)).count(), 4);
}

#[test]
fn slaves_save_and_load_their_state() {
    let mut s = RegSlave::new(0x50);
    s.start(false);
    s.write(3);
    s.write(9);
    let mut t = RegSlave::new(0x50);
    assert!(t.load(&s.save()));
    assert_eq!(t.mem[3], 9);
    assert!(!t.load(&[1, 2, 3]));
}
