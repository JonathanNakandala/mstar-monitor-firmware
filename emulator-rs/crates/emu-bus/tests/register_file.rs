//! `RegisterFile` behaviours: rules, ports, learn mode, DMA hooks, XC sub-banks.
#![allow(clippy::unwrap_used, clippy::panic)]

use emu_bus::rules::{BDMA, BDMA_STATUS, BdmaEngine, UnmodelledBdma, boot_rules};
use emu_bus::{DocumentedData, LatchView, MapControl, MmioPort, RegisterFile, StrictTable};
use emu_core::{EmuError, EmuResult};
use std::cell::Cell;
use std::rc::Rc;

fn table() -> StrictTable {
    StrictTable::load("{\n  \"0xa0000010\": {\"access\":\"rw\",\"phase\":\"app\",\"assumed_zero\":false}\n}\n").unwrap()
}

fn file(learn: bool, engine: Box<dyn BdmaEngine>) -> (RegisterFile, MapControl) {
    let ctl = MapControl::new();
    let rules = boot_rules(ctl.clone(), engine, &DocumentedData::embedded());
    (RegisterFile::new(table(), learn, rules), ctl)
}

struct Fake(Rc<Cell<u32>>, bool);

impl BdmaEngine for Fake {
    fn start(&mut self, regs: &dyn LatchView, _phase: &str) -> EmuResult<()> {
        self.0.set(regs.latched(BDMA + 0x10, 2));
        self.1 = true;
        Ok(())
    }
    fn started(&self) -> bool {
        self.1
    }
    fn result(&self) -> u32 {
        0xCAFE_F00D
    }
}

#[test]
fn latch_strict_and_learn() {
    let (mut r, _) = file(false, Box::new(UnmodelledBdma));
    r.write_at(0xa000_0010, 4, 0x1234_5678).unwrap();
    assert_eq!(r.read_at(0xa000_0010, 2), Ok(0x5678));
    assert_eq!(r.read_at(0xa000_0014, 1), Err(EmuError::UnknownRegister(0xa000_0014.into())));
    let (mut l, _) = file(true, Box::new(UnmodelledBdma));
    assert_eq!(l.read_at(0xa000_0014, 1), Ok(0));
    assert!(l.strict().table().get(0xa000_0014).is_some());
    assert!(l.read_before_write().contains(&0xa000_0014));
}

#[test]
fn dma_status_result_and_start() {
    let seen = Rc::new(Cell::new(0));
    let (mut r, _) = file(true, Box::new(Fake(seen.clone(), false)));
    assert_eq!(r.read_at(BDMA_STATUS, 1), Ok(0));
    r.write_at(BDMA + 0x10, 2, 0x4321).unwrap();
    r.write_at(BDMA, 2, 1).unwrap();
    assert_eq!(seen.get(), 0x4321);
    assert_eq!(r.read_at(BDMA_STATUS, 1), Ok(8));
    assert_eq!(r.read_at(BDMA + 0x30, 2), Ok(0xF00D));
    assert_eq!(r.read_at(BDMA + 0x34, 2), Ok(0xCAFE));
    let (mut u, _) = file(false, Box::new(UnmodelledBdma));
    assert!(u.write_at(BDMA, 2, 1).is_err());
}

#[test]
fn xc_subbanks_are_separate() {
    let (mut r, _) = file(true, Box::new(UnmodelledBdma));
    r.write_at(0xa020_5e00, 1, 1).unwrap();
    r.write_at(0xa020_5e40, 1, 0xaa).unwrap();
    r.write_at(0xa020_5e00, 1, 2).unwrap();
    assert_eq!(r.read_at(0xa020_5e40, 1), Ok(0));
    r.write_at(0xa020_5e00, 1, 1).unwrap();
    assert_eq!(r.read_at(0xa020_5e40, 1), Ok(0xaa));
}

#[test]
fn strobes_read_clear_and_remap_flips_the_map() {
    let (mut r, ctl) = file(false, Box::new(UnmodelledBdma));
    r.write_at(0xa020_5e09, 1, 0xff).unwrap();
    assert_eq!(r.read_at(0xa020_5e09, 1), Ok(0x7f));
    r.write_at(0xa020_1f00, 1, 0x2f).unwrap();
    assert!(!ctl.xip());
}

struct Port;
impl MmioPort for Port {
    fn owns(&self, addr: u32) -> bool {
        addr == 0xa000_0999
    }
    fn read(&mut self, _a: u32, _s: u32) -> EmuResult<u32> {
        Ok(7)
    }
    fn write(&mut self, _a: u32, _s: u32, _v: u32) -> EmuResult<()> {
        Ok(())
    }
}

#[test]
fn ports_bypass_the_table() {
    let (mut r, _) = file(false, Box::new(UnmodelledBdma));
    assert!(r.read_at(0xa000_0999, 1).is_err());
    r.add_port(Box::new(Port));
    assert_eq!(r.read_at(0xa000_0999, 1), Ok(7));
}

/// A port over the sub-bank select and one register of the window, as a model of one sub-bank is.
struct SelectPort;
impl MmioPort for SelectPort {
    fn owns(&self, addr: u32) -> bool {
        addr == 0xa020_5e00 || addr == 0xa020_5e80
    }
    fn read(&mut self, _a: u32, _s: u32) -> EmuResult<u32> {
        Ok(7)
    }
    fn write(&mut self, _a: u32, _s: u32, _v: u32) -> EmuResult<()> {
        Ok(())
    }
}

#[test]
fn a_port_that_takes_the_subbank_select_does_not_merge_the_subbanks() {
    let (mut r, _) = file(true, Box::new(UnmodelledBdma));
    r.add_port(Box::new(SelectPort));
    r.write_at(0xa020_5e00, 1, 0x2e).unwrap();
    r.write_at(0xa020_5e40, 1, 0xaa).unwrap();
    r.write_at(0xa020_5e00, 4, 0x22).unwrap();
    assert_eq!(r.latch().subbank(), 0x22);
    r.write_at(0xa020_5e40, 1, 0).unwrap();
    r.write_at(0xa020_5e00, 1, 0x2e).unwrap();
    assert_eq!(r.read_at(0xa020_5e40, 1), Ok(0xaa));
}
