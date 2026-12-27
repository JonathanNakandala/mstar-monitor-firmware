//! The `SoC` EDID SRAM write window of the Dell UP2718Q: records which EDID bytes the firmware hands to the
//! `DisplayPort` receivers. Read-only model: it keeps what the application writes and answers nothing else; there is no
//! host side (no I2C-over-AUX reads are served) and nothing here can edit or send an EDID.
//!
//! The protocol, from the loader `0x213125` (label; run-time 0x216925) and the byte helper `0x129dd` [C code read, run
//! traced by `emu-machine/tests/edid_sram.rs`]. Registers are RIU handles of bank 0x3E; the byte address of handle `h`
//! is `0xA0000000 + 2h - (h & 1)` ([`crate::capture_window::address_of`]):
//!
//! * `0x3EEB` ([`SELECT`]): which 128-byte block of the SRAM is addressed. The loader writes `port*4 + 0x10 + k` for
//!   block `k` of a port, or only the low five bits (`mask 0x1f`) on the route through `0x129dd` [C];
//! * `0x3E4B` ([`OFFSET`]): byte index in the block, 0 to 0x7f [C];
//! * `0x3E4C` ([`DATA`]): the byte to store [C];
//! * `0x3E43` ([`CTRL`]) bit 5 ([`STROBE`]): the firmware sets it to commit `DATA` at `OFFSET` of block `SELECT`, then
//!   polls bit 5 of `0x3E7B` until it reads 0 [C]. That the strobe bit clears itself and that `0x3E7B` bit 5 is the
//!   busy flag is [I] (the plain latch of the strict table gives the same firmware-visible result, busy always 0).
//!
//! What is [U]: the SRAM size and whether `OFFSET` bit 7 or the high bits of `SELECT` mean something; the host side
//! (the receiver answers I2C-over-AUX reads of 0x50 from this SRAM, [I]).
//! Register evidence rows: `emu-bus/data/rust_documented.tsv`.

use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

/// `0x3EEB`: block select.
pub const SELECT: u32 = 0xA000_7DD5;
/// `0x3E4B`: byte index.
pub const OFFSET: u32 = 0xA000_7C95;
/// `0x3E4C`: data byte.
pub const DATA: u32 = 0xA000_7C98;
/// `0x3E43`: control byte, the write strobe is [`STROBE`].
pub const CTRL: u32 = 0xA000_7C85;
/// Bit 5 of [`CTRL`].
pub const STROBE: u8 = 0x20;
/// Bytes per block.
pub const BLOCK: usize = 128;
/// Recorded strobes (the log keeps the first ones; counters keep counting).
pub const LOG_CAP: usize = 1 << 16;

/// One committed byte.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Store {
    /// Block select at the strobe.
    pub select: u8,
    /// Byte index at the strobe.
    pub offset: u8,
    /// The byte.
    pub data: u8,
}

/// The write window and the SRAM contents behind it.
#[derive(Clone, Debug, Default)]
pub struct EdidSram {
    select: u8,
    offset: u8,
    data: u8,
    ctrl: u8,
    sram: BTreeMap<(u8, u8), u8>,
    /// Strobes seen, whether or not the log still has room.
    pub strobes: u64,
    /// Strobes that stored to a byte which already held a value (a reload).
    pub overwrites: u64,
    /// The strobes in order, up to [`LOG_CAP`].
    pub log: Vec<Store>,
}

impl EdidSram {
    /// An empty SRAM.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// True for the four owned register bytes.
    #[must_use]
    pub fn owns(addr: u32) -> bool {
        matches!(addr, SELECT | OFFSET | DATA | CTRL)
    }

    /// Reads a register byte (the strobe bit always reads 0).
    #[must_use]
    pub fn read(&self, addr: u32) -> u8 {
        match addr {
            SELECT => self.select,
            OFFSET => self.offset,
            DATA => self.data,
            CTRL => self.ctrl & !STROBE,
            _ => 0,
        }
    }

    /// Writes a register byte; a control write with [`STROBE`] set commits the data byte.
    pub fn write(&mut self, addr: u32, value: u8) {
        match addr {
            SELECT => self.select = value,
            OFFSET => self.offset = value,
            DATA => self.data = value,
            CTRL => {
                self.ctrl = value & !STROBE;
                if value & STROBE != 0 {
                    self.commit();
                }
            }
            _ => {}
        }
    }

    fn commit(&mut self) {
        let store = Store { select: self.select, offset: self.offset, data: self.data };
        self.strobes += 1;
        if self.sram.insert((store.select, store.offset), store.data).is_some() {
            self.overwrites += 1;
        }
        if self.log.len() < LOG_CAP {
            self.log.push(store);
        }
    }

    /// The byte last stored at `(select, offset)`.
    #[must_use]
    pub fn byte(&self, select: u8, offset: u8) -> Option<u8> {
        self.sram.get(&(select, offset)).copied()
    }

    /// The block selects that hold at least one byte, ascending.
    #[must_use]
    pub fn selects(&self) -> Vec<u8> {
        self.sram.keys().map(|k| k.0).collect::<BTreeSet<_>>().into_iter().collect()
    }

    /// Block `select` if all of its [`BLOCK`] bytes were stored.
    #[must_use]
    pub fn block(&self, select: u8) -> Option<[u8; BLOCK]> {
        let mut out = [0u8; BLOCK];
        for (i, slot) in (0u8..).zip(out.iter_mut()) {
            *slot = self.byte(select, i)?;
        }
        Some(out)
    }

    /// `count` consecutive blocks from `first` as one EDID, if every byte was stored.
    #[must_use]
    pub fn edid(&self, first: u8, count: u8) -> Option<Vec<u8>> {
        let mut out = Vec::with_capacity(usize::from(count) * BLOCK);
        for k in 0..count {
            out.extend_from_slice(&self.block(first.checked_add(k)?)?);
        }
        Some(out)
    }
}

/// The select value of block `block` of the port the firmware numbers `port` (`port * 4 + 0x10 + block`) [C].
#[must_use]
pub const fn select_of(port: u8, block: u8) -> u8 {
    port * 4 + 0x10 + block
}

/// The register-file port that serves the four bytes (attach with `Machine::add_port`).
pub struct EdidSramPort(pub Rc<RefCell<EdidSram>>);

impl MmioPort for EdidSramPort {
    fn owns(&self, addr: u32) -> bool {
        EdidSram::owns(addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        byte_only(size)?;
        Ok(u32::from(self.0.borrow().read(addr)))
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        byte_only(size)?;
        self.0.borrow_mut().write(addr, (value & 0xFF) as u8);
        Ok(())
    }
}

fn byte_only(size: u32) -> EmuResult<()> {
    if size == 1 {
        Ok(())
    } else {
        Err(EmuError::InvalidArgument(format!("EDID SRAM registers are byte registers, not {size}")))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::capture_window::address_of;
    use emu_bus::{DocumentedData, Kind};

    fn put(s: &mut EdidSram, select: u8, offset: u8, data: u8) {
        s.write(SELECT, select);
        s.write(OFFSET, offset);
        s.write(DATA, data);
        s.write(CTRL, STROBE);
    }

    #[test]
    fn addresses_are_the_bank_3e_handles() {
        assert_eq!([SELECT, OFFSET, DATA, CTRL], [0x3EEB, 0x3E4B, 0x3E4C, 0x3E43].map(address_of));
        assert_eq!(select_of(4, 1), 0x21);
    }

    #[test]
    fn a_strobe_commits_and_clears_itself() {
        let mut s = EdidSram::new();
        put(&mut s, 0x20, 5, 0xAB);
        assert_eq!(s.byte(0x20, 5), Some(0xAB));
        assert_eq!((s.read(CTRL) & STROBE, s.strobes, s.overwrites), (0, 1, 0));
        s.write(CTRL, 0); // not a strobe
        s.write(CTRL, 0x01); // other bits alone do not store
        assert_eq!(s.strobes, 1);
        put(&mut s, 0x20, 5, 0xCD);
        assert_eq!((s.byte(0x20, 5), s.overwrites), (Some(0xCD), 1));
    }

    #[test]
    fn a_block_needs_all_128_bytes() {
        let mut s = EdidSram::new();
        for i in 0..128u8 {
            put(&mut s, 0x20, i, i ^ 0x5A);
        }
        assert!(s.block(0x20).is_some());
        assert_eq!(s.block(0x21), None);
        assert_eq!(s.edid(0x20, 2), None);
        put(&mut s, 0x21, 0, 1);
        assert_eq!((s.selects(), s.block(0x21)), (vec![0x20, 0x21], None));
    }

    #[test]
    fn port_serves_bytes_only() {
        let mut p = EdidSramPort(Rc::new(RefCell::new(EdidSram::new())));
        assert!(p.owns(DATA) && !p.owns(DATA + 1));
        assert!(p.write(DATA, 4, 1).is_err());
        p.write(DATA, 1, 0x1FF).unwrap_or_default();
        assert_eq!(p.read(DATA, 1).unwrap_or(0), 0xFF);
    }

    #[test]
    fn rust_table_lists_the_four_bytes() {
        let docs = DocumentedData::embedded();
        let allowed = |a: u32, k: Kind| docs.ranges.iter().any(|d| d.allows(a, k, 0));
        for a in [OFFSET, DATA, SELECT] {
            assert!(allowed(a, Kind::Write), "{a:#x}");
        }
        assert!(allowed(CTRL, Kind::Read) && allowed(CTRL, Kind::Write));
        assert!(!allowed(DATA + 1, Kind::Write));
        assert!(!allowed(DATA, Kind::Read), "the strict table keeps the data registers write-only");
    }
}
