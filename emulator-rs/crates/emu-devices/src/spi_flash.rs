//! The serial flash controller registers at 0xA0001000 that "way A" of reading the flash drives (see `emu-machine/src/flash_ways.rs`).
//! Port of the reference emulator's `flashread`. The offsets follow driver code for another `MStar` chip
//! (16-bit register `n` at byte `4n`): command (+0x04), address low/high (+0x08/+0x0C), read data (+0x14), chip-select
//! release (+0x20), read request (+0x30) [I; the accesses of the Dell's own driver agree]. A read request with bit 0
//! set and command 3 (read) loads the next byte; `lag` models a data register that still holds the previous byte when
//! the driver reads it. The ready flags (+0x54, +0x58) are not modelled: no monitor read of them is known. The
//! wrapper/probe drivers that call the firmware stay in the machine layer.

use crate::codec::{Reader, Writer};
use crate::{Device, Region};
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::sync::Arc;

/// CPU address of the window (`BASE + 0x1000`).
pub const BASE: u32 = 0xA000_1000;
/// Window size.
pub const SIZE: u32 = 0x40;
const COMMAND: u32 = 0x04;
const ADDRESS_LOW: u32 = 0x08;
const ADDRESS_HIGH: u32 = 0x0C;
const DATA: u32 = 0x14;
const READ_REQUEST: u32 = 0x30;
const READ_COMMAND: u32 = 3;

/// One logged register access.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SpiAccess {
    /// True for a store.
    pub write: bool,
    /// Register offset.
    pub offset: u32,
    /// Value read or written.
    pub value: u32,
}

/// The controller. The flash image is shared (read-only) with the machine.
#[derive(Clone, Debug)]
pub struct SpiFlashController {
    flash: Arc<[u8]>,
    lag: bool,
    low: u32,
    high: u32,
    command: u32,
    data: u32,
    next: u32,
    requests: u64,
    /// Every access, in order.
    pub log: Vec<SpiAccess>,
}

impl Default for SpiFlashController {
    fn default() -> Self {
        Self::new(Arc::from(Vec::new()), false)
    }
}

impl SpiFlashController {
    /// A controller reading `flash`; `lag` selects the lagging data register.
    #[must_use]
    pub fn new(flash: Arc<[u8]>, lag: bool) -> Self {
        Self { flash, lag, low: 0, high: 0, command: 0, data: 0, next: 0, requests: 0, log: Vec::new() }
    }

    /// Bytes requested since the last command write.
    #[must_use]
    pub fn requests(&self) -> u64 {
        self.requests
    }

    fn read_next(&mut self) {
        let start = u64::from(self.high) << 16 | u64::from(self.low);
        let len = self.flash.len() as u64;
        let at = if len == 0 { 0 } else { (start + self.requests) % len };
        let found = u32::from(self.flash.get(at as usize).copied().unwrap_or(0xFF));
        self.requests += 1;
        if self.lag {
            (self.data, self.next) = (self.next, found);
        } else {
            self.data = found;
        }
    }
}

impl Region for SpiFlashController {
    fn size(&self) -> u32 {
        SIZE
    }

    fn read(&mut self, offset: u32, _width: Width) -> EmuResult<u32> {
        let value = if offset == DATA { self.data } else { 0 };
        self.log.push(SpiAccess { write: false, offset, value });
        Ok(value)
    }

    fn write(&mut self, offset: u32, _width: Width, value: u32) -> EmuResult<()> {
        self.log.push(SpiAccess { write: true, offset, value });
        match offset {
            ADDRESS_LOW => self.low = value,
            ADDRESS_HIGH => self.high = value,
            COMMAND => (self.command, self.requests) = (value, 0),
            READ_REQUEST if value & 1 != 0 && self.command == READ_COMMAND => self.read_next(),
            _ => {}
        }
        Ok(())
    }
}

impl Device for SpiFlashController {
    fn base(&self) -> Addr {
        Addr::new(BASE)
    }

    /// Registers and log; the flash image itself is not part of the snapshot (the machine owns it).
    fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        w.bool(self.lag).u32(self.low).u32(self.high).u32(self.command).u32(self.data).u32(self.next);
        w.u64(self.requests).u32(self.log.len() as u32);
        for e in &self.log {
            w.bool(e.write).u32(e.offset).u32(e.value);
        }
        w.finish()
    }

    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(data);
        let lag = r.bool()?;
        let regs = [r.u32()?, r.u32()?, r.u32()?, r.u32()?, r.u32()?];
        let requests = r.u64()?;
        let mut log = Vec::new();
        for _ in 0..r.u32()? {
            log.push(SpiAccess { write: r.bool()?, offset: r.u32()?, value: r.u32()? });
        }
        r.done().map_err(|_| EmuError::InvalidImage("spi snapshot has trailing bytes".into()))?;
        self.lag = lag;
        [self.low, self.high, self.command, self.data, self.next] = regs;
        (self.requests, self.log) = (requests, log);
        Ok(())
    }
}
