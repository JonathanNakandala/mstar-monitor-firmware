//! Rebuilds the overdrive SRAMs from the register bytes the firmware writes (XC sub-bank 0x16).
//!
//! The port protocol is what the stock loader does: 16:02 non-zero opens SRAM access; per bank a data byte, then a
//! 16-bit address whose bit 15 starts the write. Two engine banks are watched (0x102F and 0x102B), each with its own
//! sub-bank select at offset 0. No pixel path and no timing is modelled.
#![allow(clippy::indexing_slicing)] // fixed-size arrays, indices come from matched constants

use crate::table::{BANKS, Table};
use std::collections::BTreeMap;

/// CPU addresses of the two engine register banks (`0xA0000000 + bank * 2`).
pub const ENGINES: [u32; 2] = [0xA020_5E00, 0xA020_5600];
/// Bytes of one register bank in the CPU window.
pub const BANK_BYTES: u32 = 0x200;
const SUB: u8 = 0x16;
const DATA: [u8; 4] = [0x06, 0x0C, 0x12, 0x18];
const ADDRESS: [u8; 4] = [0x04, 0x0A, 0x10, 0x16];

/// One engine's state.
#[derive(Clone, Debug, Default)]
pub struct Engine {
    sub: u8,
    /// Last byte written to each register of sub-bank 0x16.
    pub regs: BTreeMap<u8, u8>,
    /// SRAM contents by address, banks A to D.
    pub sram: [BTreeMap<u16, u8>; 4],
    /// Data strobes seen (rewrites included).
    pub strobes: u64,
    /// Strobes while 16:02 was zero (ignored).
    pub closed_strobes: u64,
    /// Strobes while 16:20 bit 0 (overdrive enable) was set.
    pub strobes_while_on: u64,
}

impl Engine {
    /// The register byte, if it was written.
    #[must_use]
    pub fn reg(&self, r: u8) -> Option<u8> {
        self.regs.get(&r).copied()
    }

    fn put(&mut self, offset: u32, value: u8) {
        if offset == 0 {
            self.sub = value;
            return;
        }
        if self.sub != SUB || offset % 4 > 1 {
            return;
        }
        // CPU offset to register byte: two bytes of every four are used.
        let Ok(r) = u8::try_from(offset / 4 * 2 + offset % 4) else { return };
        self.regs.insert(r, value);
        let Some(bank) = ADDRESS.iter().position(|a| *a + 1 == r) else { return };
        if value & 0x80 == 0 {
            return;
        }
        if self.reg(0x02).unwrap_or(0) == 0 {
            self.closed_strobes += 1;
            return;
        }
        let address = u16::from_be_bytes([value & 0x7F, self.reg(ADDRESS[bank]).unwrap_or(0)]);
        self.sram[bank].insert(address, self.reg(DATA[bank]).unwrap_or(0));
        self.strobes += 1;
        self.strobes_while_on += u64::from(self.reg(0x20).unwrap_or(0) & 1);
    }

    /// The grid held by the SRAMs (`None` unless every stored entry was written).
    #[must_use]
    pub fn table(&self) -> Option<Table> {
        let mut t = Table::identity();
        for (b, sram) in BANKS.iter().zip(&self.sram) {
            for i in 0..b.len {
                let v = sram.get(&u16::try_from(i).ok()?)?;
                t.0[b.prev0 + 2 * (i / 16)][b.cur0 + 2 * (i % 16)] = *v;
            }
        }
        Some(t)
    }

    /// Entries written per bank.
    #[must_use]
    pub fn counts(&self) -> [usize; 4] {
        std::array::from_fn(|i| self.sram[i].len())
    }
}

/// Both engines.
#[derive(Clone, Debug, Default)]
pub struct Capture(pub [Engine; 2]);

impl Capture {
    /// One store of `size` bytes (little endian) at CPU address `addr`; other addresses are ignored.
    pub fn write(&mut self, addr: u32, size: u8, value: u32) {
        for (i, byte) in value.to_le_bytes().into_iter().take(usize::from(size)).enumerate() {
            let a = addr.wrapping_add(i as u32);
            for (engine, base) in self.0.iter_mut().zip(ENGINES) {
                if (base..base + BANK_BYTES).contains(&a) {
                    engine.put(a - base, byte);
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn reg(c: &mut Capture, r: u8, v: u8) {
        let a = ENGINES[0] + u32::from(r >> 1) * 4 + u32::from(r & 1);
        c.write(a, 1, u32::from(v));
    }

    #[test]
    fn a_strobe_stores_the_data_byte() {
        let mut c = Capture::default();
        c.write(ENGINES[0], 1, 0x16);
        reg(&mut c, 0x06, 7);
        reg(&mut c, 0x04, 2);
        reg(&mut c, 0x05, 0x81);
        assert_eq!(c.0[0].closed_strobes, 1);
        reg(&mut c, 0x02, 0x0E);
        reg(&mut c, 0x05, 0x81);
        assert_eq!(c.0[0].sram[0].get(&0x0102), Some(&7));
        assert!(c.0[0].table().is_none());
    }
}
