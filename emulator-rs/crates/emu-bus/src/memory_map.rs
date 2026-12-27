//! The Python `Memory` layout built on a [`Bus`].

use crate::map::{DRAM_SIZE, FILL, FLASH_SIZE, MMIO, MMIO_SIZE, SRAM, SRAM_SIZE, UNCACHED, WINDOW};
use crate::{Bus, FlashWindow, LowMemory, MapControl, Ram, Region, SharedFlash, SharedRam};
use emu_core::{Addr, EmuError, EmuResult, Width};
use std::collections::BTreeMap;
use std::rc::Rc;

/// The whole address map of the reference emulator's `memory` [C]:
///
/// | range | what |
/// |---|---|
/// | 0..0x0fffffff | flash (XIP) until [`MapControl::set_xip`]`(false)`, then DRAM |
/// | 0x80000000.. | the same DRAM, uncached alias |
/// | 0xa0000000.. | hardware registers, mapped with [`MemoryMap::map_mmio`] |
/// | 0xb0000000..+64 KiB | on-chip SRAM, fill 0x5a |
/// | 0xc0000000..+16 MiB | flash window, only while `window_on` |
///
/// Wild reads: a load that hits no region is a `BadAccess` unless its exact address was allowed with
/// [`MemoryMap::allow_wild`]; then it returns 0x5a bytes and is counted.
pub struct MemoryMap {
    bus: Bus,
    control: MapControl,
    flash: SharedFlash,
    dram: SharedRam,
    wild_allowed: BTreeMap<u32, String>,
    wild_reads: BTreeMap<u32, u32>,
}

impl MemoryMap {
    /// Builds the map around a 16 MiB flash image.
    ///
    /// # Errors
    /// [`EmuError::InvalidImage`] if `flash` is not 16 MiB.
    pub fn new(flash: Vec<u8>) -> EmuResult<Self> {
        if flash.len() != FLASH_SIZE as usize {
            return Err(EmuError::InvalidImage(format!("the flash image must be 16 MiB, got {} bytes", flash.len())));
        }
        let flash = SharedFlash::new(flash);
        let control = MapControl::new();
        let dram = SharedRam::new(Ram::new(DRAM_SIZE, FILL));
        let mut bus = Bus::new();
        let low = LowMemory::new(flash.clone(), dram.clone(), control.clone());
        bus.add_mapped(Box::new(low), Addr::new(0))?;
        bus.add_mapped(Box::new(dram.clone()), UNCACHED)?;
        bus.add_mapped(Box::new(Ram::new(SRAM_SIZE, FILL)), SRAM)?;
        bus.add_mapped(Box::new(FlashWindow::new(flash.clone(), control.clone())), WINDOW)?;
        Ok(Self { bus, control, flash, dram, wild_allowed: BTreeMap::new(), wild_reads: BTreeMap::new() })
    }

    /// Maps the hardware register space (16 MiB at 0xa0000000), normally a `RegisterFile`.
    ///
    /// # Errors
    /// [`EmuError::InvalidArgument`] if the region is not [`MMIO_SIZE`] long or the space is taken.
    pub fn map_mmio(&mut self, region: Box<dyn Region>) -> EmuResult<()> {
        if region.size() != MMIO_SIZE {
            return Err(EmuError::InvalidArgument("the register space is 16 MiB".into()));
        }
        self.bus.add_mapped(region, MMIO).map(|_| ())
    }

    /// The memory switches (xip, window).
    #[must_use]
    pub fn control(&self) -> MapControl {
        self.control.clone()
    }

    /// The flash image (shared, read-only), for the DMA engine.
    #[must_use]
    pub fn flash(&self) -> Rc<[u8]> {
        self.flash.image()
    }

    /// The flash chip itself, shared with the views and replaceable ([`SharedFlash::replace`]).
    #[must_use]
    pub fn shared_flash(&self) -> SharedFlash {
        self.flash.clone()
    }

    /// The physical DRAM (shared), for the DMA engine and snapshots.
    #[must_use]
    pub fn dram(&self) -> SharedRam {
        self.dram.clone()
    }

    /// The underlying bus.
    pub fn bus_mut(&mut self) -> &mut Bus {
        &mut self.bus
    }

    /// Allows loads from exactly `addr` even though no region is there; they read 0x5a bytes.
    pub fn allow_wild(&mut self, addr: Addr, why: &str) {
        self.wild_allowed.insert(addr.get(), why.to_owned());
    }

    /// How many times each allowed wild address was read.
    #[must_use]
    pub fn wild_reads(&self) -> &BTreeMap<u32, u32> {
        &self.wild_reads
    }

    /// Loads, with the wild-read allowance applied.
    ///
    /// # Errors
    /// `BadAccess` outside every region (and not allowed), or whatever a region returns.
    pub fn read(&mut self, addr: Addr, width: Width) -> EmuResult<u32> {
        match self.bus.read(addr, width) {
            Err(EmuError::BadAccess { .. }) if self.is_wild(addr) => {
                *self.wild_reads.entry(addr.get()).or_insert(0) += 1;
                Ok(0x5a5a_5a5a & width.mask())
            }
            other => other,
        }
    }

    /// Puts back the wild-read counts of a snapshot.
    pub fn set_wild_reads(&mut self, reads: BTreeMap<u32, u32>) {
        self.wild_reads = reads;
    }

    fn is_wild(&self, addr: Addr) -> bool {
        addr.offset_in(MMIO, MMIO_SIZE).is_none() && self.wild_allowed.contains_key(&addr.get())
    }

    /// Stores.
    ///
    /// # Errors
    /// `BadAccess` outside every region, `ReadOnlyStore` to flash, or whatever a region returns.
    pub fn write(&mut self, addr: Addr, width: Width, value: u32) -> EmuResult<()> {
        self.bus.write(addr, width, value)
    }

    /// Side-effect-free block read; register space is refused.
    ///
    /// # Errors
    /// `BadAccess` outside every region; `InvalidArgument` for register space.
    pub fn read_block(&self, addr: Addr, out: &mut [u8]) -> EmuResult<()> {
        self.bus.read_block(addr, out)
    }
}
