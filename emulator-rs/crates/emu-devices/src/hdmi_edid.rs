//! The Dell's external HDMI EDID EEPROMs at pin level: what the firmware's bit-banged I2C master drives and
//! reads on the two HDMI DDC pads, with a 24C02-class part behind each of the three banks of each port.
//!
//! Registers (bank handles of the application, byte address = `0xA0000000 + 2 * handle - (handle & 1)`):
//! * pad bytes `0xA0000900/901` (HDMI 1, handles `0x480/0x481`) and `0xA0000908/909` (HDMI 2, `0x484/0x485`): the
//!   firmware always writes the same bit to both bytes, bit 3 = SCL, bit 4 = SDA (clock bit 3 high with data bit 4 falling
//!   is its start condition, `0x27ff82`) [C: code]. The two bytes behave as an output-enable/level pair like the
//!   `0xA0000840` window [I]; modelled open-drain: a line is pulled low when the bit is clear in either byte [A].
//! * input bytes `0xA0000904` (HDMI 1) and `0xA000090C` (HDMI 2): bit 4 is the SDA level the firmware polls for the
//!   ACK (`0x27eef7`) [C]; bit 3 is given the SCL level [A]; bit 0 is the cable-detect pad, 0 = cable present in the
//!   scenario evidence [C: `inputsignal.rs`], and the first-boot programmer's gate needs bit 0 of both set (`0x27ed02`)
//!   [C]. The default here is 0 (unchanged behaviour); [`HdmiEdid::set_no_cable`] is the harness override [A].
//! * bank select: `0xA0000840` bit 2 / 3 (handle `0x420`, HDMI 1 / 2) and `0xA0000868` bit 0 / 1 (handle `0x434`),
//!   written as (level, then the paired byte cleared) by the variant handlers (`0x27f6c9`): 1 = released, 0 = low [I].
//!   (0,0) HDR bank, (1,0) SDR bank, (0,1) PBP bank [C: handlers]; (1,1) selects no part [A]. Three parts or one part
//!   with three banks behind a mux is not known [U]; the model has three parts per port.
//! * `0xA0000858` / `0xA000085C` (handles `0x42c/0x42e`) bit 3: set before and cleared after each page loop
//!   (`0x27f834`, `0x27f856`) [C]; a write-enable or bus-enable pin [U]. Not enforced; the number of times the window
//!   (858 bit set, 85C bit clear) opened is counted.

use crate::ddc_eeprom::Eeprom24c02;
use crate::i2c_bus::I2cBus;
use crate::i2c_decode::PinDecoder;
use crate::i2c_slaves::I2cSlave;
use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use std::cell::RefCell;
use std::rc::Rc;

/// Bank of the Smart HDR EDID (ids 0x0d, 0x17) [C].
pub const HDR: usize = 0;
/// Bank of the SDR EDID (ids 0x0e, 0x18; 0x0f, 0x19 are never programmed) [C].
pub const SDR: usize = 1;
/// Bank of the PBP EDID (ids 0x10, 0x1a) [C].
pub const PBP: usize = 2;
const SCL: u8 = 0x08;
const SDA: u8 = 0x10;
const OWNED: [u32; 10] = [0x900, 0x901, 0x904, 0x908, 0x909, 0x90C, 0x858, 0x85C, 0x868, 0x86C];
const BASE: u32 = 0xA000_0000;

/// A part shared between the bus and the test that inspects it.
struct Shared(Rc<RefCell<Eeprom24c02>>);

impl I2cSlave for Shared {
    fn address(&self) -> u8 {
        self.0.borrow().address()
    }
    fn ready(&mut self) -> bool {
        self.0.borrow_mut().ready()
    }
    fn start(&mut self, read: bool) {
        self.0.borrow_mut().start(read);
    }
    fn write(&mut self, byte: u8) -> bool {
        self.0.borrow_mut().write(byte)
    }
    fn read(&mut self) -> u8 {
        self.0.borrow_mut().read()
    }
    fn stop(&mut self) {
        self.0.borrow_mut().stop();
    }
    fn save(&self) -> Vec<u8> {
        self.0.borrow().save()
    }
    fn load(&mut self, data: &[u8]) -> bool {
        self.0.borrow_mut().load(data)
    }
}

/// One HDMI port: three parts, a pin decoder for each, and which one the select bits connect now.
struct Port {
    parts: Vec<Rc<RefCell<Eeprom24c02>>>,
    pins: Vec<PinDecoder>,
    selected: Option<usize>,
}

impl Port {
    fn new() -> Self {
        let parts: Vec<_> = (0..3).map(|_| Rc::new(RefCell::new(Eeprom24c02::new()))).collect();
        let pins = parts
            .iter()
            .map(|p| {
                let mut bus = I2cBus::new();
                bus.attach(Box::new(Shared(Rc::clone(p))));
                PinDecoder::new(bus)
            })
            .collect();
        Self { parts, pins, selected: None }
    }

    fn drive(&self) -> u8 {
        self.selected.and_then(|b| self.pins.get(b)).map_or(1, PinDecoder::drive)
    }
}

/// The two ports with their parts.
pub struct HdmiEdid {
    bytes: [Option<u8>; 10],
    ports: Vec<Port>,
    select_source: Option<Box<dyn Fn() -> u8>>,
    no_cable: bool,
    window: bool,
    /// How often the window (`0xA0000858` bit 3 set, `0xA000085C` bit 3 clear) opened.
    pub window_opens: u32,
}

impl Default for HdmiEdid {
    fn default() -> Self {
        Self::new()
    }
}

impl HdmiEdid {
    /// Six erased parts, pads untouched, cable-detect bits 0.
    #[must_use]
    pub fn new() -> Self {
        Self {
            bytes: [None; 10],
            ports: vec![Port::new(), Port::new()],
            select_source: None,
            no_cable: false,
            window: false,
            window_opens: 0,
        }
    }

    /// The part of `port` (0 = HDMI 1, 1 = HDMI 2) in `bank` ([`HDR`], [`SDR`], [`PBP`]); out-of-range numbers wrap.
    #[must_use]
    pub fn part(&self, port: usize, bank: usize) -> Rc<RefCell<Eeprom24c02>> {
        let found = self.ports.get(port % 2).and_then(|p| p.parts.get(bank % 3));
        found.map_or_else(|| Rc::new(RefCell::new(Eeprom24c02::new())), Rc::clone)
    }

    /// The bus events seen by one part's decoder (start, address, data, stop).
    #[must_use]
    pub fn events(&self, port: usize, bank: usize) -> &[crate::i2c_bus::BusEvent] {
        self.ports.get(port % 2).and_then(|p| p.pins.get(bank % 3)).map_or(&[], |d| d.bus().log.as_slice())
    }

    /// Where the `0xA0000840` byte (the select bits' output-enable byte, owned by the settings EEPROM window) is read.
    pub fn set_select_source(&mut self, source: Box<dyn Fn() -> u8>) {
        self.select_source = Some(source);
    }

    /// Harness override [A]: both cable-detect inputs read 1 (no source attached), which is what the first-boot
    /// programmer's gate needs. Real-hardware meaning [I]: a first boot with no HDMI source cable plugged in.
    pub fn set_no_cable(&mut self, on: bool) {
        self.no_cable = on;
    }

    /// The bank the port's select bits choose now, `None` for (1,1) or an unwired source.
    #[must_use]
    pub fn bank_of(&self, port: usize) -> Option<usize> {
        let oen = self.select_source.as_ref().map_or(0, |f| f());
        let a = oen & (4 << port) != 0;
        let b = self.byte(0x868) & (1 << port) != 0;
        match (a, b) {
            (false, false) => Some(HDR),
            (true, false) => Some(SDR),
            (false, true) => Some(PBP),
            (true, true) => None,
        }
    }

    fn index(offset: u32) -> Option<usize> {
        OWNED.iter().position(|o| *o == offset)
    }

    fn byte(&self, offset: u32) -> u8 {
        Self::index(offset).and_then(|i| self.bytes.get(i).copied().flatten()).unwrap_or(0)
    }

    fn pad_low(&self, port: usize, mask: u8) -> bool {
        let at = 0x900 + 8 * port as u32;
        [at, at + 1]
            .iter()
            .any(|o| Self::index(*o).and_then(|i| self.bytes.get(i).copied().flatten()).is_some_and(|v| v & mask == 0))
    }

    fn level(&self, port: usize, mask: u8) -> u8 {
        let slave = if mask == SDA { self.ports.get(port).map_or(1, Port::drive) } else { 1 };
        u8::from(!self.pad_low(port, mask)) & slave
    }

    fn refresh(&mut self, port: usize) {
        let sel = self.bank_of(port);
        let (scl, sda) = (u8::from(!self.pad_low(port, SCL)), u8::from(!self.pad_low(port, SDA)));
        let Some(p) = self.ports.get_mut(port) else { return };
        if sel != p.selected {
            if let Some(old) = p.selected.and_then(|b| p.pins.get_mut(b)) {
                old.disconnect();
            }
            p.selected = sel;
        }
        if let Some(pins) = sel.and_then(|b| p.pins.get_mut(b)) {
            pins.update(scl, sda);
        }
    }

    fn input(&self, port: usize) -> u8 {
        let cable = u8::from(self.no_cable);
        cable | (self.level(port, SCL) * SCL) | (self.level(port, SDA) * SDA)
    }
}

impl MmioPort for HdmiEdid {
    fn owns(&self, addr: u32) -> bool {
        addr.checked_sub(BASE).is_some_and(|o| Self::index(o).is_some())
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let off = addr - BASE;
        if size != 1 {
            return Err(EmuError::InvalidArgument(format!("HDMI EDID pad registers are byte registers, not {size}")));
        }
        Ok(u32::from(match off {
            0x904 => self.input(0),
            0x90C => self.input(1),
            _ => self.byte(off),
        }))
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let off = addr - BASE;
        if size != 1 {
            return Err(EmuError::InvalidArgument(format!("HDMI EDID pad registers are byte registers, not {size}")));
        }
        if let Some(cell) = Self::index(off).and_then(|i| self.bytes.get_mut(i)) {
            *cell = Some((value & 0xFF) as u8);
        }
        match off {
            0x900 | 0x901 => self.refresh(0),
            0x908 | 0x909 => self.refresh(1),
            0x858 | 0x85C => {
                let open = self.byte(0x858) & SCL != 0 && self.byte(0x85C) & SCL == 0;
                self.window_opens += u32::from(open && !self.window);
                self.window = open;
            }
            _ => {}
        }
        Ok(())
    }
}

/// The register-file port: the model shared with the machine and with tests.
pub struct HdmiEdidPort(pub Rc<RefCell<HdmiEdid>>);

impl MmioPort for HdmiEdidPort {
    fn owns(&self, addr: u32) -> bool {
        self.0.borrow().owns(addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        self.0.borrow_mut().read(addr, size)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        self.0.borrow_mut().write(addr, size, value)
    }
}
