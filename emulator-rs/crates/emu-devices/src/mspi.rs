//! The MSPI side of the Dell LED link: the chip-select line and the record of what went out on the wire.
//!
//! What the firmware touches [C, `emu trace` of the booted Dell]: one
//! register of the MSPI bank (RIU 0x1011, byte offset 0xBE, CPU address `0xA020237C`), read then written as a
//! bit-0 read-modify-write by the chip-select routine (code at 0x23d532): the driver clears the bit before it starts
//! the DMA and sets it again once the DMA reports idle. So bit 0 is the chip-select line, low = selected [I]; the
//! other MSPI registers (clock, mode, word size) are not read back by any code path and stay with the register table.
//!
//! [`Wire`] is the state the MSPI and the LDM-DMA share (see [`crate::ldm_dma`]): the CS level and every frame the
//! DMA clocked out, in order, for the host to read.

use crate::codec::{Reader, Writer};
use crate::{Device, Region};
use emu_bus::MmioPort;
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::cell::RefCell;
use std::rc::Rc;

/// CPU address of the chip-select register (RIU 0x1011BE).
pub const BASE: u32 = 0xA020_237C;
/// The device owns this register and its neighbour byte.
pub const SIZE: u32 = 2;

/// One frame the DMA clocked out.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Frame {
    /// 0-based order number.
    pub seq: u64,
    /// The bytes on MOSI: the low byte of each 16-bit DMA entry.
    pub bytes: Vec<u8>,
    /// Chip select was asserted (bit 0 clear) when the DMA started.
    pub cs_low: bool,
    /// Chip select went high again after the frame.
    pub released: bool,
}

/// The shared wire: chip select and the captured frames.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Wire {
    /// Every frame so far.
    pub frames: Vec<Frame>,
    /// True while bit 0 of the CS register is clear.
    pub cs_low: bool,
    /// Level changes of the CS line.
    pub cs_edges: u64,
    /// DMA triggers that moved nothing (DMA not enabled or no source memory).
    pub ignored_triggers: u64,
}

/// A wire both devices hold.
pub type SharedWire = Rc<RefCell<Wire>>;

impl Wire {
    /// A wire with chip select asserted: the register reads 0 until written [I].
    #[must_use]
    pub fn shared() -> SharedWire {
        Rc::new(RefCell::new(Self { cs_low: true, ..Self::default() }))
    }

    pub(crate) fn set_cs(&mut self, low: bool) {
        if low != self.cs_low {
            self.cs_edges += 1;
        }
        self.cs_low = low;
        if let Some(last) = self.frames.last_mut().filter(|_| !low) {
            last.released = true;
        }
    }

    pub(crate) fn push(&mut self, bytes: Vec<u8>) {
        let seq = self.frames.len() as u64;
        self.frames.push(Frame { seq, bytes, cs_low: self.cs_low, released: false });
    }

    /// The bytes of every frame, oldest first.
    #[must_use]
    pub fn payloads(&self) -> Vec<&[u8]> {
        self.frames.iter().map(|f| f.bytes.as_slice()).collect()
    }
}

/// The chip-select register.
#[derive(Clone, Debug)]
pub struct Mspi {
    regs: [u8; SIZE as usize],
    wire: SharedWire,
}

impl Mspi {
    /// The register on `wire`.
    #[must_use]
    pub fn new(wire: SharedWire) -> Self {
        Self { regs: [0; SIZE as usize], wire }
    }
}

impl Default for Mspi {
    fn default() -> Self {
        Self::new(Wire::shared())
    }
}

impl Region for Mspi {
    fn size(&self) -> u32 {
        SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        let at = offset as usize;
        let bytes =
            self.regs.get(at..at + width.bytes()).ok_or(EmuError::BadAccess { addr: Addr::new(offset), width })?;
        Ok(bytes.iter().rev().fold(0, |v, b| v << 8 | u32::from(*b)))
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        let at = offset as usize;
        let bytes =
            self.regs.get_mut(at..at + width.bytes()).ok_or(EmuError::BadAccess { addr: Addr::new(offset), width })?;
        for (i, b) in bytes.iter_mut().enumerate() {
            *b = (value >> (8 * i)) as u8;
        }
        if offset == 0 {
            let low = self.regs.first().is_some_and(|b| b & 1 == 0);
            self.wire.borrow_mut().set_cs(low);
        }
        Ok(())
    }
}

impl Device for Mspi {
    fn base(&self) -> Addr {
        Addr::new(BASE)
    }

    fn snapshot(&self) -> Vec<u8> {
        let wire = self.wire.borrow();
        let mut w = Writer::new();
        w.bytes(&self.regs)
            .bool(wire.cs_low)
            .u64(wire.cs_edges)
            .u64(wire.ignored_triggers)
            .u32(wire.frames.len() as u32);
        for f in &wire.frames {
            w.bytes(&f.bytes).bool(f.cs_low).bool(f.released);
        }
        w.finish()
    }

    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(data);
        let regs: [u8; SIZE as usize] =
            r.bytes()?.try_into().map_err(|_| EmuError::InvalidImage("mspi snapshot: register size".into()))?;
        let (cs_low, cs_edges, ignored_triggers) = (r.bool()?, r.u64()?, r.u64()?);
        let mut frames = Vec::new();
        for seq in 0..u64::from(r.u32()?) {
            frames.push(Frame { seq, bytes: r.bytes()?.to_vec(), cs_low: r.bool()?, released: r.bool()? });
        }
        r.done().map_err(|_| EmuError::InvalidImage("mspi snapshot has trailing bytes".into()))?;
        self.regs = regs;
        *self.wire.borrow_mut() = Wire { frames, cs_low, cs_edges, ignored_triggers };
        Ok(())
    }
}

/// The register as a port of the register file (it serves its two bytes before the strict table).
pub struct MspiPort(pub Rc<RefCell<Mspi>>);

impl MmioPort for MspiPort {
    fn owns(&self, addr: u32) -> bool {
        (BASE..BASE + SIZE).contains(&addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let width =
            Width::from_bytes(size as usize).ok_or_else(|| EmuError::InvalidArgument(format!("access size {size}")))?;
        self.0.borrow_mut().read(addr - BASE, width)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let width =
            Width::from_bytes(size as usize).ok_or_else(|| EmuError::InvalidArgument(format!("access size {size}")))?;
        self.0.borrow_mut().write(addr - BASE, width, value)
    }
}
