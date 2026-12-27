//! The BDMA / CRC engine of the stock boot: a port of Python `Bus._bdma` behind the register layer's `BdmaEngine`.
//! Task D's `Bdma` is a stand-alone device with its own latch; the register layer instead hands the engine a
//! view of ITS latch, so the machine carries this thin engine and reuses D's constants and CRC.

use emu_bus::rules::{BDMA, BDMA_MODE, BdmaEngine};
use emu_bus::{HwAccess, LatchView, Region, SharedFlash, SharedRam};
use emu_core::{Addr, EmuError, EmuResult};
use emu_devices::bdma::CRC_LOOP;
use emu_devices::codec::{Reader, Writer};
use emu_devices::crc::{POLY, crc32_boot_update};

/// The all-ones CRC seed some applications give the engine (the loaders use 0) [I].
const SEED_ONES: u32 = 0xFFFF_FFFF;
use std::cell::RefCell;
use std::rc::Rc;

const DRAM_SIZE: u64 = 0x1000_0000;
const COPY: u32 = 0x4045;
const COPY_DRAM: u32 = 0x4040;
const CRC: u32 = 0x0345;
const CRC_DRAM: u32 = 0x0340;

/// The serve-session guard of the flash source: `None` until armed, then the flash ranges a transfer may read.
pub type FlashGuard = Rc<RefCell<Option<Vec<(u32, u32)>>>>;

/// One log line: kind (0 withheld, 1 copy, 2 crc, 3 board no-op mode), source, destination or result, length.
pub type DmaEntry = (u8, u32, u32, u32);

/// What the engine remembers (and a snapshot keeps).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct DmaState {
    /// Set once a transfer succeeded (status reads `DONE`).
    pub started: bool,
    /// The last CRC.
    pub result: u32,
    /// Every transfer so far.
    pub log: Vec<DmaEntry>,
}

impl DmaState {
    pub(crate) fn encode(&self, w: &mut Writer) {
        w.bool(self.started).u32(self.result).u32(self.log.len() as u32);
        for (k, a, b, c) in &self.log {
            w.u8(*k).u32(*a).u32(*b).u32(*c);
        }
    }

    pub(crate) fn decode(r: &mut Reader<'_>) -> EmuResult<Self> {
        let (started, result, n) = (r.bool()?, r.u32()?, r.u32()?);
        let log = (0..n).map(|_| Ok((r.u8()?, r.u32()?, r.u32()?, r.u32()?))).collect::<EmuResult<_>>()?;
        Ok(Self { started, result, log })
    }
}

/// The engine. `state` is shared so the machine can snapshot and report it.
pub(crate) struct MachineDma {
    flash: SharedFlash,
    dram: SharedRam,
    state: Rc<RefCell<DmaState>>,
    withheld: Vec<(u32, u32)>,
    noop_modes: Vec<u32>,
    /// Applied to a destination address before use (`0xFFFF_FFFF`: none).
    destination_mask: u32,
    guard: FlashGuard,
}

impl MachineDma {
    /// Returns the engine and the handle of its flash guard (see [`FlashGuard`]). `withheld` are the flash ranges a flash-to-DRAM copy zeroes, `noop_modes` the modes that complete without moving
    /// anything, `destination_mask` clears address bits the board's applications set (all from the board profile).
    pub(crate) fn new(
        flash: SharedFlash,
        dram: SharedRam,
        state: Rc<RefCell<DmaState>>,
        (withheld, noop_modes, destination_mask): (Vec<(u32, u32)>, Vec<u32>, u32),
    ) -> (Self, FlashGuard) {
        let guard = FlashGuard::default();
        (Self { flash, dram, state, withheld, noop_modes, destination_mask, guard: Rc::clone(&guard) }, guard)
    }

    fn bad() -> EmuError {
        EmuError::UnknownRegister(Addr::new(BDMA_MODE))
    }

    fn source(&self, from_dram: bool, source: u32, length: u32) -> EmuResult<Vec<u8>> {
        let space = if from_dram { DRAM_SIZE } else { self.flash.len() as u64 };
        if u64::from(source) + u64::from(length) > space {
            return Err(Self::bad());
        }
        let mut data = vec![0u8; length as usize];
        if from_dram {
            self.dram.with(|r| r.read_block(source, &mut data))?;
            self.dram.note_hw(HwAccess { by: "bdma", write: false, start: source, len: length });
        } else {
            let end = source as usize + length as usize;
            self.flash
                .with(|f| f.get(source as usize..end).map(|src| data.copy_from_slice(src)))
                .ok_or_else(Self::bad)?;
            self.apply_guard(source, &mut data);
        }
        Ok(data)
    }

    /// Once the guard is armed (a request put its own code in RAM), every flash byte outside the allowed ranges reads
    /// as zero, for copies and for the CRC alike (a CRC over a withheld range would leak 32 bits of it). Deny by default.
    fn apply_guard(&self, source: u32, data: &mut [u8]) {
        let guard = self.guard.borrow();
        let Some(allowed) = guard.as_ref() else { return };
        let start = u64::from(source);
        let mut keep = vec![false; data.len()];
        for &(low, high) in allowed {
            let first = start.max(u64::from(low));
            let end = (start + data.len() as u64).min(u64::from(high));
            if first < end
                && let Some(k) = keep.get_mut((first - start) as usize..(end - start) as usize)
            {
                k.fill(true);
            }
        }
        let mut zeroed = 0u32;
        for (b, k) in data.iter_mut().zip(&keep) {
            if !k && *b != 0 {
                *b = 0;
                zeroed += 1;
            }
        }
        if zeroed > 0 {
            self.state.borrow_mut().log.push((0, source, 0, data.len() as u32));
        }
    }

    fn copy(
        &mut self,
        from_dram: bool,
        (source, destination, length): (u32, u32, u32),
        mut data: Vec<u8>,
    ) -> EmuResult<()> {
        if u64::from(destination) + u64::from(length) > DRAM_SIZE {
            return Err(Self::bad());
        }
        for &(low, high) in &self.withheld {
            let end = (u64::from(source) + u64::from(length)).min(u64::from(high)) as u32;
            let first = source.max(low);
            if first < end && !from_dram {
                let range = (first - source) as usize..(end - source) as usize;
                data.get_mut(range).ok_or_else(Self::bad)?.fill(0);
                self.state.borrow_mut().log.push((0, first, destination, end - first));
            }
        }
        self.dram.with(|r| r.write_block(destination, &data))?;
        self.dram.note_hw(HwAccess { by: "bdma", write: true, start: destination, len: length });
        self.state.borrow_mut().log.push((1, source, destination, length));
        Ok(())
    }
}

impl BdmaEngine for MachineDma {
    fn start(&mut self, regs: &dyn LatchView, phase: &str) -> EmuResult<()> {
        let pair = |low: u32| regs.latched(BDMA + low, 2) | regs.latched(BDMA + low + 4, 2) << 16;
        let mode = regs.latched(BDMA_MODE, 2);
        let (source, destination, length) = (pair(0x10), pair(0x18) & self.destination_mask, pair(0x20));
        let from_dram = matches!(mode, COPY_DRAM | CRC_DRAM);
        if self.noop_modes.contains(&mode) {
            let mut state = self.state.borrow_mut();
            state.log.push((3, source, destination, length));
            state.started = true;
            return Ok(());
        }
        if !matches!(mode, COPY | COPY_DRAM | CRC | CRC_DRAM) {
            return Err(Self::bad());
        }
        let data = self.source(from_dram, source, length)?;
        if matches!(mode, COPY | COPY_DRAM) {
            self.copy(from_dram, (source, destination, length), data)?;
        } else {
            let seed = pair(0x30);
            if pair(0x28) != POLY || (seed != 0 && seed != SEED_ONES) {
                return Err(Self::bad());
            }
            let result = crc32_boot_update(seed, &data);
            let entry = (2, source, result, length);
            let mut state = self.state.borrow_mut();
            state.result = result;
            state.log.push(entry);
            if phase == "stage2" && state.log.iter().filter(|e| **e == entry).count() >= CRC_LOOP {
                return Err(EmuError::CrcLoop(format!("{result:#010x} over flash {source:#x}+{length:#x}")));
            }
        }
        self.state.borrow_mut().started = true;
        Ok(())
    }

    fn started(&self) -> bool {
        self.state.borrow().started
    }

    fn result(&self) -> u32 {
        self.state.borrow().result
    }
}
