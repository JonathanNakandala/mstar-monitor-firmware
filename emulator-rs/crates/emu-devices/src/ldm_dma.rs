//! The LDM-DMA of the Dell LED link: a one-shot DMA that clocks a RAM buffer out of the MSPI.
//!
//! Registers of RIU bank 0x1010 (CPU `0xA0202000 + 2 * RIU offset`, `+1` for the odd byte); every behaviour below is
//! what the driver's own accesses need [C: `emu trace` of the booted Dell, code at 0x23c8bb, 0x23d508, 0x23d524,
//! 0x23dd7d] and the names are inferences [I]:
//!
//! | byte | register | model |
//! |---|---|---|
//! | `+0x00` | mode (RIU 0x101000) | latch; 0 = one-shot (`0x23c8bb(1)` writes it) |
//! | `+0x01` bit 0 | busy | reads 1 for `busy_polls` reads after a start, then 0; the driver's ready test (`0x23d508`) is `!bit0` |
//! | `+0x04/+0x05` | length (RIU 0x101002) | 16-bit entry count; the start-up code writes 0x031A = 794 |
//! | `+0x10` bit 0 | start (RIU 0x101008) | a write with bit 0 set starts one transfer; the bit clears itself |
//! | `+0x18` bit 0 | enable (RIU 0x10100C) | the start is ignored unless set |
//!
//! Everything else in the first 0x100 bytes (the four entries at +0x80..+0xB9, the status bytes the table lists) is a
//! plain latch, as the register table had it. The transfer reads `length` 16-bit entries from the firmware's DMA
//! buffer and sends the low byte of each; the high bytes are never written by the firmware [C]. [U] No register
//! carries the buffer address in anything the Dell firmware writes, so the host gives it ([`LdmDma::set_source`]).
//! [U] Clock, word timing and the busy time are not modelled (the 794-byte frame takes about 0.7 ms at 9 MHz [I],
//! less than the 1 ms tick that polls the bit, so `busy_polls` is 0 unless a test asks for more).

use crate::codec::{Reader, Writer};
use crate::mspi::SharedWire;
use crate::{Device, Region};
use emu_bus::{HwAccess, MmioPort, SharedRam};
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::cell::RefCell;
use std::rc::Rc;

/// CPU address of the first register (RIU bank 0x1010).
pub const BASE: u32 = 0xA020_2000;
/// Bytes the device owns (the registers 0x00..0x7F of the bank).
pub const SIZE: u32 = 0x100;
const BUSY: usize = 0x01;
const LENGTH: usize = 0x04;
const START: usize = 0x10;
const ENABLE: usize = 0x18;
/// Most entries one transfer takes (the 16 x 50 DMA table of the Dell is 800).
pub const MAX_ENTRIES: usize = 0x1000;
const DRAM_MASK: u32 = 0x0FFF_FFFF;

/// What makes the DMA start a transfer.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Trigger {
    /// The Dell: a write of bit 0 to the start register (`+0x10`), with the enable bit (`+0x18`) set [C].
    #[default]
    StartBit,
    /// KTC M27P20 and Cooler Master GP27U: the firmware never touches the start or the enable register; per
    /// update it writes control byte `+0x00` = 0x81 (the value the Dell's mode-2 setter `0x23c8bb(2)` writes) and then
    /// the length (`+0x04`, `+0x05`), and the interrupt handler raises the chip select afterwards [C: bus trace]. The
    /// trigger point itself is [U]: the model starts the transfer when the high length byte is written while control
    /// bit 0 is set (the last register write before the chip select rises; the buffer is complete before the first of
    /// the writes, so another trigger point would put the same bytes on the wire [C: buffer unchanged between them]).
    LengthWrite,
}

/// The DMA.
#[derive(Clone, Debug)]
pub struct LdmDma {
    regs: [u8; SIZE as usize],
    wire: SharedWire,
    dram: Option<SharedRam>,
    source: u32,
    /// Reads of the busy bit that still see 1.
    pub busy_left: u32,
    /// Busy reads after each start.
    pub busy_polls: u32,
    /// What starts a transfer (configuration; not part of a snapshot).
    pub trigger: Trigger,
}

impl LdmDma {
    /// A DMA on `wire` with no memory attached (a start is then counted and ignored).
    #[must_use]
    pub fn new(wire: SharedWire) -> Self {
        Self {
            regs: [0; SIZE as usize],
            wire,
            dram: None,
            source: 0,
            busy_left: 0,
            busy_polls: 1,
            trigger: Trigger::StartBit,
        }
    }

    /// Gives the DMA the DRAM it reads and the address of its buffer (the CPU address or the 0x80000000 alias).
    pub fn attach(&mut self, dram: SharedRam, source: u32) {
        self.dram = Some(dram);
        self.set_source(source);
    }

    /// Moves the buffer address.
    pub fn set_source(&mut self, source: u32) {
        self.source = source & DRAM_MASK;
    }

    fn reg(&self, at: usize) -> u8 {
        self.regs.get(at).copied().unwrap_or(0)
    }

    fn start(&mut self) {
        let entries = usize::from(self.reg(LENGTH)) | usize::from(self.reg(LENGTH + 1)) << 8;
        let mut wire = self.wire.borrow_mut();
        let Some(dram) = self
            .dram
            .as_ref()
            .filter(|_| (self.trigger == Trigger::LengthWrite || self.reg(ENABLE) & 1 != 0) && entries <= MAX_ENTRIES)
        else {
            wire.ignored_triggers += 1;
            return;
        };
        let mut raw = vec![0u8; entries * 2];
        if dram.with(|r| r.read_block(self.source, &mut raw)).is_err() {
            wire.ignored_triggers += 1;
            return;
        }
        dram.note_hw(HwAccess { by: "ldm-dma", write: false, start: self.source, len: raw.len() as u32 });
        wire.push(raw.chunks(2).map(|e| e.first().copied().unwrap_or(0)).collect());
        self.busy_left = self.busy_polls;
    }

    fn read_byte(&mut self, at: usize) -> EmuResult<u8> {
        let value =
            self.regs.get(at).copied().ok_or(EmuError::BadAccess { addr: Addr::new(at as u32), width: Width::Byte })?;
        if at != BUSY {
            return Ok(value);
        }
        let busy = self.busy_left > 0;
        self.busy_left = self.busy_left.saturating_sub(1);
        Ok(value & !1 | u8::from(busy))
    }

    fn write_byte(&mut self, at: usize, value: u8) -> EmuResult<()> {
        let slot =
            self.regs.get_mut(at).ok_or(EmuError::BadAccess { addr: Addr::new(at as u32), width: Width::Byte })?;
        *slot = value;
        let started = match self.trigger {
            Trigger::StartBit => at == START && value & 1 != 0,
            Trigger::LengthWrite => at == LENGTH + 1 && self.reg(0) & 1 != 0,
        };
        if started {
            self.start();
            if let Some(slot) = self.regs.get_mut(START) {
                *slot &= !1;
            }
        }
        Ok(())
    }
}

impl Region for LdmDma {
    fn size(&self) -> u32 {
        SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        let mut value = 0;
        for i in 0..width.bytes() {
            value |= u32::from(self.read_byte(offset as usize + i)?) << (8 * i);
        }
        Ok(value)
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        for i in 0..width.bytes() {
            self.write_byte(offset as usize + i, (value >> (8 * i)) as u8)?;
        }
        Ok(())
    }
}

impl Device for LdmDma {
    fn base(&self) -> Addr {
        Addr::new(BASE)
    }

    /// Registers, source and busy state; the wire is the MSPI's to snapshot and the DRAM the machine's.
    fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        w.bytes(&self.regs).u32(self.source).u32(self.busy_left).u32(self.busy_polls);
        w.finish()
    }

    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(data);
        let regs: [u8; SIZE as usize] =
            r.bytes()?.try_into().map_err(|_| EmuError::InvalidImage("ldm-dma snapshot: register size".into()))?;
        let (source, busy_left, busy_polls) = (r.u32()?, r.u32()?, r.u32()?);
        r.done().map_err(|_| EmuError::InvalidImage("ldm-dma snapshot has trailing bytes".into()))?;
        (self.regs, self.source, self.busy_left, self.busy_polls) = (regs, source, busy_left, busy_polls);
        Ok(())
    }
}

/// The DMA as a port of the register file (it serves its 0x100 bytes before the strict table).
pub struct LdmDmaPort(pub Rc<RefCell<LdmDma>>);

fn width(size: u32) -> EmuResult<Width> {
    Width::from_bytes(size as usize).ok_or_else(|| EmuError::InvalidArgument(format!("access size {size}")))
}

impl MmioPort for LdmDmaPort {
    fn owns(&self, addr: u32) -> bool {
        (BASE..BASE + SIZE).contains(&addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        self.0.borrow_mut().read(addr - BASE, width(size)?)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        self.0.borrow_mut().write(addr - BASE, width(size)?, value)
    }
}
