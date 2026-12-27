//! The BDMA engine (0xA0201200): flash or DRAM to DRAM copies and CRC-32, as `Bus._bdma` in `devices.py` models it.
//!
//! Registers (all plain latches except the ones named): +0x00 start (bit 0 starts), +0x04 status (reads `0x08` once
//! anything ran, else 0), +0x08 mode, +0x10/+0x14 source, +0x18/+0x1C destination, +0x20/+0x24 length, +0x28/+0x2C
//! polynomial, +0x30/+0x34 seed (the same offsets double as result low/high on reads of +0x30/+0x34, which return the
//! CRC halves). Nothing here is measured on the chip: each behaviour is the Python assumption that makes the stock
//! boot take its success path [I].
//!
//! The engine needs memory, which a [`Region`] cannot reach. Two ways to give it: [`Bdma::with_memory`] (the transfer
//! runs inside the start write, like Python, so its errors surface from the write) or, without memory attached, the
//! start write only sets a pending flag and the machine calls [`Bdma::execute`] after it ([`Bdma::take_pending`]).

use crate::codec::{Reader, Writer};
use crate::crc::{POLY, crc32_boot};
use crate::{Device, Region};
use emu_bus::{LatchRegion, map};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// CPU address of the first register.
pub const BASE: u32 = 0xA020_1200;
/// Window size served (registers run to +0x37).
pub const SIZE: u32 = 0x40;
const STATUS: u32 = 0x04;
const MODE: u32 = 0x08;
const RESULT_LOW: u32 = 0x30;
const RESULT_HIGH: u32 = 0x34;
/// Mode: flash to DRAM copy.
pub const MODE_COPY: u32 = 0x4045;
/// Mode: CRC-32 over flash.
pub const MODE_CRC: u32 = 0x0345;
/// Mode: DRAM to DRAM copy [I: assumed from the mode bits].
pub const MODE_COPY_DRAM: u32 = 0x4040;
/// Mode: CRC-32 over DRAM [I: assumed from the mode bits].
pub const MODE_CRC_DRAM: u32 = 0x0340;
const DONE: u32 = 0x08;
/// Content protection: the security processor's partition (0109) is never handed over; zeros are copied instead [C].
pub const SECURITY_START: u32 = 0x15_E478;
/// End of the withheld range (exclusive).
pub const SECURITY_END: u32 = 0x17_E480;
/// Stage 2 computing the same CRC this many times means the monitor would not boot.
pub const CRC_LOOP: usize = 4;

mod types;

pub use types::{DmaKind, DmaLog, DmaMemory, DmaSpace};

/// The engine.
pub struct Bdma {
    latch: LatchRegion,
    result: u32,
    started: bool,
    stage2: bool,
    pending: bool,
    log: Vec<DmaLog>,
    memory: Option<Box<dyn DmaMemory>>,
}

impl std::fmt::Debug for Bdma {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Bdma").field("started", &self.started).field("log", &self.log).finish_non_exhaustive()
    }
}

fn unmodelled() -> EmuError {
    EmuError::UnknownRegister(Addr::new(BASE + MODE))
}

impl Default for Bdma {
    fn default() -> Self {
        Self::new()
    }
}

impl Bdma {
    /// An engine with no memory attached (see the module docs).
    #[must_use]
    pub fn new() -> Self {
        Self {
            latch: LatchRegion::new(SIZE),
            result: 0,
            started: false,
            stage2: false,
            pending: false,
            log: Vec::new(),
            memory: None,
        }
    }

    /// An engine that runs transfers inside the start write.
    #[must_use]
    pub fn with_memory(memory: Box<dyn DmaMemory>) -> Self {
        Self { memory: Some(memory), ..Self::new() }
    }

    /// Marks the boot phase: in stage 2 a CRC computed [`CRC_LOOP`] times with the same arguments is an error.
    pub fn set_stage2(&mut self, on: bool) {
        self.stage2 = on;
    }

    /// The log of what ran.
    #[must_use]
    pub fn log(&self) -> &[DmaLog] {
        &self.log
    }

    /// True once if a start write arrived with no memory attached; the caller then runs [`Bdma::execute`].
    pub fn take_pending(&mut self) -> bool {
        std::mem::take(&mut self.pending)
    }

    fn latched(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        self.latch.read(offset, width)
    }

    fn pair(&mut self, low: u32) -> EmuResult<u32> {
        Ok(self.latched(low, Width::Half)? | self.latched(low + 4, Width::Half)? << 16)
    }

    /// Runs the transfer the registers describe.
    ///
    /// # Errors
    /// [`EmuError::UnknownRegister`] for a mode, source, destination or CRC parameter the model has no assumption for;
    /// [`EmuError::Stuck`] for the stage-2 CRC loop; whatever the memory refuses.
    pub fn execute(&mut self, mem: &mut dyn DmaMemory) -> EmuResult<()> {
        let mode = self.latched(MODE, Width::Half)?;
        let (source, destination, length) = (self.pair(0x10)?, self.pair(0x18)?, self.pair(0x20)?);
        let from_dram = matches!(mode, MODE_COPY_DRAM | MODE_CRC_DRAM);
        let space = if from_dram { DmaSpace::Dram } else { DmaSpace::Flash };
        if u64::from(source) + u64::from(length) > mem.len(space) {
            return Err(unmodelled());
        }
        let mut data = vec![0u8; length as usize];
        mem.read(space, source, &mut data)?;
        match mode {
            MODE_COPY | MODE_COPY_DRAM => self.copy(mem, (source, destination, length), from_dram, data)?,
            MODE_CRC | MODE_CRC_DRAM => self.crc(source, length, &data)?,
            _ => return Err(unmodelled()),
        }
        self.started = true;
        Ok(())
    }

    fn copy(
        &mut self,
        mem: &mut dyn DmaMemory,
        at: (u32, u32, u32),
        from_dram: bool,
        mut data: Vec<u8>,
    ) -> EmuResult<()> {
        let (source, destination, length) = at;
        if u64::from(destination) + u64::from(length) > u64::from(map::DRAM_SIZE) {
            return Err(unmodelled());
        }
        let first = source.max(SECURITY_START);
        let last = (u64::from(source) + u64::from(length)).min(u64::from(SECURITY_END)) as u32;
        if first < last && !from_dram {
            let from = (first - source) as usize;
            if let Some(part) = data.get_mut(from..from + (last - first) as usize) {
                part.fill(0);
            }
            self.log.push(DmaLog { kind: DmaKind::Withheld, source: first, value: destination, length: last - first });
        }
        mem.write_dram(destination, &data)?;
        self.log.push(DmaLog { kind: DmaKind::Copy, source, value: destination, length });
        Ok(())
    }

    fn crc(&mut self, source: u32, length: u32, data: &[u8]) -> EmuResult<()> {
        let (poly, seed) = (self.pair(0x28)?, self.pair(0x30)?);
        if poly != POLY || seed != 0 {
            return Err(unmodelled());
        }
        self.result = crc32_boot(data);
        let entry = DmaLog { kind: DmaKind::Crc, source, value: self.result, length };
        self.log.push(entry);
        if self.stage2 && self.log.iter().filter(|e| **e == entry).count() >= CRC_LOOP {
            return Err(EmuError::Stuck(format!(
                "CRC {:#010x} over flash {source:#x}+{length:#x} computed again and again",
                self.result
            )));
        }
        Ok(())
    }
}

impl Region for Bdma {
    fn size(&self) -> u32 {
        SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        match offset {
            STATUS => Ok(if self.started { DONE } else { 0 }),
            RESULT_LOW => Ok(self.result & 0xFFFF),
            RESULT_HIGH => Ok(self.result >> 16),
            _ => self.latched(offset, width),
        }
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        self.latch.write(offset, width, value)?;
        if offset == 0 && value & 1 != 0 {
            match self.memory.take() {
                Some(mut mem) => {
                    let run = self.execute(mem.as_mut());
                    self.memory = Some(mem);
                    run?;
                }
                None => self.pending = true,
            }
        }
        Ok(())
    }
}

impl Device for Bdma {
    fn base(&self) -> Addr {
        Addr::new(BASE)
    }

    fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        w.u32(self.result).bool(self.started).bool(self.stage2).bool(self.pending);
        let latch: Vec<(u32, u8)> = self.latch.iter().collect();
        w.u32(latch.len() as u32);
        for (a, b) in latch {
            w.u32(a).u8(b);
        }
        w.u32(self.log.len() as u32);
        for e in &self.log {
            let kind = match e.kind {
                DmaKind::Withheld => 0,
                DmaKind::Copy => 1,
                DmaKind::Crc => 2,
            };
            w.u8(kind).u32(e.source).u32(e.value).u32(e.length);
        }
        w.finish()
    }

    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(data);
        let (result, started, stage2, pending) = (r.u32()?, r.bool()?, r.bool()?, r.bool()?);
        let mut latch = LatchRegion::new(SIZE);
        for _ in 0..r.u32()? {
            let (a, b) = (r.u32()?, r.u8()?);
            latch.write(a, Width::Byte, u32::from(b))?;
        }
        let mut log = Vec::new();
        for _ in 0..r.u32()? {
            let kind = match r.u8()? {
                0 => DmaKind::Withheld,
                1 => DmaKind::Copy,
                2 => DmaKind::Crc,
                k => return Err(EmuError::InvalidImage(format!("bdma log kind {k}"))),
            };
            log.push(DmaLog { kind, source: r.u32()?, value: r.u32()?, length: r.u32()? });
        }
        r.done()?;
        (self.result, self.started, self.stage2, self.pending) = (result, started, stage2, pending);
        (self.latch, self.log) = (latch, log);
        Ok(())
    }
}
