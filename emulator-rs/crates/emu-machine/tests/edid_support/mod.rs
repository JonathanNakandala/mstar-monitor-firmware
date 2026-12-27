//! Shared rig of the tests: boot the Dell with the EDID SRAM window attached, read what was served, and the
//! built-in defaults and the stored slots of the settings EEPROM. Offline; nothing leaves the emulator.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use crate::common::{patched_image, stock_image};
use emu_devices::edid_sram::{EdidSram, select_of};
use emu_devices::eeprom::I2cEeprom;
use emu_machine::{BOOT_LIMIT, MAIN_LOOP, Machine};
use std::cell::RefCell;
use std::rc::Rc;

/// Entry of the boot slot validator (label 0x27cdab, run-time = label + 0x3800) [C].
pub const VALIDATOR: u32 = 0x28_05AB;
/// Variant picker (label 0x20f258) [C].
pub const PICK_VARIANT: u32 = 0x21_2A58;
/// Pointer to the settings block (`*0x3bfd70`) [C].
pub const SETTINGS_PTR: u32 = 0x3B_FD70;
#[allow(unused_imports)]
pub use emu_machine::{EDID_DEFAULT_IDS as IDS, EDID_DEFAULTS as DEFAULTS};
/// EEPROM address of stored slot 0 (id 0x37); slot n is at `SLOT_AT + 0x100 * n` [C].
pub const SLOT_AT: usize = 0x0DB2;
/// Bytes of a block pair.
pub const PAIR: usize = 256;
/// Offsets the firmware patches into a default it serves: serial bytes, week, year, the serial text descriptor and
/// the checksums [C].
pub const PATCHED: [(usize, usize); 4] = [(0x0c, 0x11), (0x4d, 0x59), (0x7f, 0x7f), (0xff, 0xff)];

pub struct Rig {
    pub m: Machine,
    pub sram: Rc<RefCell<EdidSram>>,
}

pub fn image() -> Option<Vec<u8>> {
    patched_image(&stock_image()?)
}

/// Boots with the window attached and `eeprom` on the pins; `pre` runs at the entry of the slot validator, before
/// any default is read (the place for an in-memory edit of a default).
pub fn boot(image: &[u8], eeprom: I2cEeprom, pre: impl FnOnce(&mut Machine)) -> Rig {
    let mut m = Machine::from_flash(image).unwrap();
    let sram = m.attach_edid_sram();
    m.attach_eeprom(eeprom);
    m.run_until(&[VALIDATOR], BOOT_LIMIT).unwrap();
    pre(&mut m);
    m.run_until(&[MAIN_LOOP], BOOT_LIMIT).unwrap();
    Rig { m, sram }
}

impl Rig {
    /// The block pair on receiver `port` (0 = DP A, 1 = DP B).
    pub fn served(&self, port: u8) -> Vec<u8> {
        self.sram.borrow().edid(select_of(port, 0), 2).unwrap()
    }

    /// The built-in default with `id`.
    pub fn default_of(&self, id: u8) -> Vec<u8> {
        self.m.edid_default(id).unwrap()
    }

    /// Writes the settings fields the variant picker reads, then runs it: (PIP/PBP byte, Smart HDR word, DP version).
    pub fn pick(&mut self, pbp: u8, hdr: bool, dp_version: u8) {
        let base = u32::from_le_bytes(self.m.read_memory(SETTINGS_PTR, 4).unwrap().try_into().unwrap());
        let high = self.m.read_memory(base + 0xc3c, 1).unwrap()[0];
        self.m.write_memory(base + 0xc56, &[pbp]).unwrap();
        self.m.write_memory(base + 0xc3c, &[if hdr { high | 0x80 } else { high & 0x7f }]).unwrap();
        self.m.write_memory(base + 0xce8, &[dp_version]).unwrap();
        self.m.call(PICK_VARIANT, &[], &[], 5_000_000).unwrap();
    }
}

pub fn product(edid: &[u8]) -> u16 {
    u16::from_le_bytes([edid[10], edid[11]])
}

pub fn sum(block: &[u8]) -> u8 {
    block.iter().fold(0, |a, b| a.wrapping_add(*b))
}

/// True if both 128-byte blocks sum to 0 and block 0 has the fixed header.
pub fn valid(edid: &[u8]) -> bool {
    edid[..8] == [0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0] && sum(&edid[..128]) == 0 && sum(&edid[128..256]) == 0
}

/// Offsets where `a` and `b` differ.
pub fn diff(a: &[u8], b: &[u8]) -> Vec<usize> {
    (0..a.len().min(b.len())).filter(|i| a[*i] != b[*i]).collect()
}

/// True if every offset is one the firmware patches into a default it serves.
pub fn only_patched(offsets: &[usize]) -> bool {
    offsets.iter().all(|o| PATCHED.iter().any(|(lo, hi)| (*lo..=*hi).contains(o)))
}

/// Puts `edid` (256 bytes) into stored slot `slot`.
pub fn store(eeprom: &mut [u8], slot: usize, edid: &[u8]) {
    let at = SLOT_AT + 0x100 * slot;
    eeprom[at..at + PAIR].copy_from_slice(edid);
}

/// Sets byte 127 or 255 so the block sums to 0.
pub fn fix_sum(edid: &mut [u8], block: usize) {
    let (lo, last) = (block * 128, block * 128 + 127);
    edid[last] = 0;
    edid[last] = sum(&edid[lo..lo + 128]).wrapping_neg();
}
