//! Shared rig of the tests: boot the Dell with the settings EEPROM and the HDMI DDC EEPROM pads attached, with the
//! first-boot gate opened by the documented harness override, and read what the firmware's bit-bang programmer stored.
//! Offline; nothing leaves the emulator.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use crate::common::{patched_image, stock_image};
use emu_devices::eeprom::I2cEeprom;
use emu_devices::hdmi_edid::{HDR, HdmiEdid, PBP, SDR};
use emu_machine::{BOOT_LIMIT, MAIN_LOOP, Machine};
use std::cell::RefCell;
use std::rc::Rc;

/// Entry of the first-boot programmer (label 0x27c976, run-time = label + 0x3800) [C].
pub const PROGRAMMER: u32 = 0x28_0176;
/// EEPROM address of the "EDIDs programmed" flag; 0x5E means programmed [C].
pub const FLAG_AT: usize = 0x0D4A;
/// The value of the flag once programmed [C].
pub const PROGRAMMED: u8 = 0x5E;
/// `(port, bank, default id)` of every slot the programmer writes (ids 0x0f and 0x19 are never programmed) [C].
pub const SLOTS: [(usize, usize, u8); 6] =
    [(0, HDR, 0x0d), (0, SDR, 0x0e), (0, PBP, 0x10), (1, HDR, 0x17), (1, SDR, 0x18), (1, PBP, 0x1a)];
/// Offsets the firmware patches into a default it programs: serial bytes, week, year, serial text, checksums [C].
pub const PATCHED: [(usize, usize); 4] = [(0x0c, 0x11), (0x4d, 0x59), (0x7f, 0x7f), (0xff, 0xff)];

pub struct Run {
    pub m: Machine,
    pub pads: Rc<RefCell<HdmiEdid>>,
    /// True if the programmer was entered during the boot.
    pub programmed: bool,
}

pub fn image() -> Option<Vec<u8>> {
    patched_image(&stock_image()?)
}

/// Boots to the main loop with `eeprom` as the settings EEPROM; `no_cable` is the gate override. `pre` runs at the
/// programmer's entry if the boot gets there (the place for an in-memory edit of a default).
pub fn boot(image: &[u8], eeprom: I2cEeprom, no_cable: bool, pre: impl FnOnce(&mut Machine)) -> Run {
    let mut m = Machine::from_flash(image).unwrap();
    m.attach_eeprom(eeprom);
    let pads = m.attach_hdmi_edid();
    pads.borrow_mut().set_no_cable(no_cable);
    let at = m.run_until(&[PROGRAMMER, MAIN_LOOP], BOOT_LIMIT).unwrap();
    let programmed = at == PROGRAMMER;
    if programmed {
        pre(&mut m);
        m.run_until(&[MAIN_LOOP], BOOT_LIMIT).unwrap();
    }
    Run { m, pads, programmed }
}

impl Run {
    /// The 256 bytes in the part of `port`/`bank`.
    pub fn stored(&self, port: usize, bank: usize) -> Vec<u8> {
        self.pads.borrow().part(port, bank).borrow().data().to_vec()
    }

    /// The settings EEPROM now.
    pub fn settings(&self) -> Vec<u8> {
        self.m.eeprom_data().unwrap()
    }

    /// Committed page writes into all six parts.
    pub fn page_writes(&self) -> usize {
        (0..2)
            .flat_map(|p| (0..3).map(move |b| (p, b)))
            .map(|(p, b)| self.pads.borrow().part(p, b).borrow().writes.len())
            .sum()
    }
}

/// Offsets where `a` and `b` differ.
pub fn diff(a: &[u8], b: &[u8]) -> Vec<usize> {
    (0..a.len().min(b.len())).filter(|i| a[*i] != b[*i]).collect()
}

/// True if every offset is one the firmware patches into a default it programs.
pub fn only_patched(offsets: &[usize]) -> bool {
    offsets.iter().all(|o| PATCHED.iter().any(|(lo, hi)| (*lo..=*hi).contains(o)))
}

pub fn sum(block: &[u8]) -> u8 {
    block.iter().fold(0, |a, b| a.wrapping_add(*b))
}
