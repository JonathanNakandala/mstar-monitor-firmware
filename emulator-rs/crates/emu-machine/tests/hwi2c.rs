//! The KTC/GP27U `hwi2c.c` bit-bang driver running against a simulated I2C bus on the GPIO pins. Skips when the
//! library image is absent. Offline: the bus is a simulation, nothing is sent anywhere.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_bus::MmioPort;
use emu_core::{EmuResult, Width};
use emu_devices::Region;
use emu_devices::gpio_i2c::{BASE, SIZE};
use emu_devices::i2c_bus::{BusEvent, I2cBus};
use emu_devices::i2c_pins::GpioBus;
use emu_devices::i2c_slaves::{NackAfter, RegSlave};
use emu_machine::cache::{self, BootTarget};
use emu_machine::{Machine, Phase};
use emu_testkit::repo_file;
use std::cell::RefCell;
use std::rc::Rc;

struct Port(Rc<RefCell<GpioBus>>);

impl MmioPort for Port {
    fn owns(&self, addr: u32) -> bool {
        (BASE..BASE + SIZE).contains(&addr)
    }
    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        self.0.borrow_mut().read(addr - BASE, Width::from_bytes(size as usize).unwrap())
    }
    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        self.0.borrow_mut().write(addr - BASE, Width::from_bytes(size as usize).unwrap(), value)
    }
}

fn ktc() -> Option<Vec<u8>> {
    let root = repo_file("firmware-library")?;
    let mut stack = vec![root];
    while let Some(dir) = stack.pop() {
        for e in std::fs::read_dir(&dir).ok()?.flatten() {
            let p = e.path();
            let n = p.file_name()?.to_str()?.to_owned();
            if p.is_dir() {
                stack.push(p);
            } else if n.contains("ktc-m27p20p_M2720-2.0.3A") && n.contains("update-image") {
                return emu_core::dump::read(p).ok();
            }
        }
    }
    None
}

const BUF: u32 = 0x00C0_0000;
const READ: u32 = 0x24_60fa;
const WRITE: u32 = 0x24_620a;
const BUDGET: u64 = 50_000_000;

/// The application, run to the first `hwi2c.c` use with `bus` on the GPIO pins.
fn booted(image: &[u8], bus: I2cBus) -> (Machine, Rc<RefCell<GpioBus>>) {
    let mut m = cache::booted(image, "ktc-m27p20p", &BootTarget::Phase(Phase::App)).unwrap();
    m.step(5_000_000).unwrap();
    let port = Rc::new(RefCell::new(GpioBus::new(bus)));
    m.add_port(Box::new(Port(Rc::clone(&port))));
    (m, port)
}

fn call(m: &mut Machine, f: u32, args: &[u32]) -> (u32, u64) {
    let before = m.cpu.icount;
    assert_eq!(m.call(f, args, &[], BUDGET).unwrap(), Machine::CALL_RETURN);
    (m.cpu.r[3], m.cpu.icount - before)
}

fn count(port: &Rc<RefCell<GpioBus>>, f: impl Fn(&BusEvent) -> bool) -> usize {
    port.borrow().bus().log.iter().filter(|e| f(e)).count()
}

/// Write four bytes at offset 0x10 and read them back through the firmware's EEPROM routines: the driver sends the
/// 16-bit offset, then data and a stop; the read sends the offset, a repeated start and the read address.
/// Pinned: 123 235 instructions for the write call and 44 279 for the read call (KTC M2720 2.0.3A).
#[test]
fn the_eeprom_driver_writes_and_reads_back_against_the_simulated_bus() {
    let Some(image) = ktc() else { return };
    let mut bus = I2cBus::new();
    bus.attach(Box::new(RegSlave::with_pointer(0x50, 0x1_0000, 2)));
    let (mut m, port) = booted(&image, bus);
    m.write_memory(BUF, &[0x11, 0x22, 0x33, 0x44]).unwrap();
    let (r3, icount) = call(&mut m, WRITE, &[0, 0x10, BUF, 4]);
    assert_eq!((r3, icount), (4, 123_235));
    assert_eq!(count(&port, |e| matches!(e, BusEvent::Stop)), 1);
    port.borrow_mut().bus_mut().clear_log();
    let (r3, icount) = call(&mut m, READ, &[0, 0x10, BUF + 0x100, 4]);
    assert_eq!((r3, icount), (1, 44_279));
    assert_eq!(m.read_memory(BUF + 0x100, 4).unwrap(), [0x11, 0x22, 0x33, 0x44]);
    assert_eq!(count(&port, |e| matches!(e, BusEvent::RepeatedStart)), 1);
    assert_eq!(count(&port, |e| matches!(e, BusEvent::Read { .. })), 4);
    let eeprom = port.borrow();
    let slave = eeprom.bus().slave(0).unwrap();
    assert_eq!(slave.save()[0x10..0x14], [0x11, 0x22, 0x33, 0x44]);
}

/// With nobody at 0x50 every address byte is refused: the driver retries (9 attempts of the read routine, 5 starts each:
/// 45 refused address bytes), gives up, and the buffer is untouched. The driver completes (no hang) in 503 501 instructions.
#[test]
fn a_nacked_address_makes_the_driver_retry_and_give_up() {
    let Some(image) = ktc() else { return };
    let mut bus = I2cBus::new();
    bus.attach(Box::new(NackAfter::new(0x20, 1)));
    let (mut m, port) = booted(&image, bus);
    m.write_memory(BUF + 0x100, &[0xEE; 4]).unwrap();
    let (_, icount) = call(&mut m, READ, &[0, 0x10, BUF + 0x100, 4]);
    assert_eq!(icount, 503_501);
    assert_eq!(count(&port, |e| matches!(e, BusEvent::Address { ack: false, .. })), 45);
    assert_eq!(count(&port, |e| matches!(e, BusEvent::Address { ack: true, .. })), 0);
    assert_eq!(m.read_memory(BUF + 0x100, 4).unwrap(), [0xEE; 4]);
}
