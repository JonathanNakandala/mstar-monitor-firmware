//! The Dell application's ADC read (`0x242774`, the cable detect sampler) against the simulated SAR ADC.
//! Skips when the stock dump is absent. Offline: nothing leaves the emulator.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]
mod common;
use common::stock_image;
use emu_bus::MmioPort;
use emu_core::{EmuResult, Width};
use emu_devices::Region;
use emu_devices::sar_adc::{BASE, SarAdc};
use emu_machine::cache::{self, BootTarget};
use std::cell::RefCell;
use std::rc::Rc;

struct Port(Rc<RefCell<SarAdc>>);

impl MmioPort for Port {
    fn owns(&self, a: u32) -> bool {
        (BASE..BASE + 0x90).contains(&a)
    }
    fn read(&mut self, a: u32, size: u32) -> EmuResult<u32> {
        self.0.borrow_mut().read(a - BASE, Width::from_bytes(size as usize).unwrap())
    }
    fn write(&mut self, a: u32, size: u32, v: u32) -> EmuResult<()> {
        self.0.borrow_mut().write(a - BASE, Width::from_bytes(size as usize).unwrap(), v)
    }
}

/// The routine reads the slot of the channel (channel 8 at `0xA0007468`, 9 at `0xA000746C`), sets bit 4 of
/// `0xA00074CD` first, debounces over at least three equal samples and returns the 10-bit sample shifted right by 2 in r3.
/// Pinned: 345 instructions for channels 8 and 9, 343 for channel 3 (three samples each).
#[test]
fn the_cable_detect_sampler_reads_the_configured_channel() {
    let Some(img) = stock_image() else { return };
    let mut m = cache::booted(&img, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let adc = Rc::new(RefCell::new(SarAdc::default()));
    adc.borrow_mut().set_channel(8, 0x3FF);
    adc.borrow_mut().set_channel(9, 0x100);
    m.add_port(Box::new(Port(Rc::clone(&adc))));
    for (ch, want, insns) in [(8u32, 0xFFu32, 345u64), (9, 0x40, 345), (3, 0, 343)] {
        let before = (m.cpu.icount, adc.borrow().samples);
        m.call(0x24_2774, &[ch], &[], 5_000_000).unwrap();
        assert_eq!(m.cpu.r[3], want, "channel {ch}");
        assert_eq!((m.cpu.icount - before.0, adc.borrow().samples - before.1), (insns, 3), "channel {ch}");
    }
    assert_eq!(adc.borrow().ctrl(), 0x10, "bit 4 of the control byte was set");
    adc.borrow_mut().set_channel(8, 0x9A << 2);
    m.call(0x24_2774, &[8], &[], 5_000_000).unwrap();
    assert_eq!(m.cpu.r[3], 0x9A, "the cable-detect threshold is compared against this value");
}
