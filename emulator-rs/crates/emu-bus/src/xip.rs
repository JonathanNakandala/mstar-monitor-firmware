//! Low memory: flash executing in place until the loader remaps 0..16 MiB to DRAM.

use crate::{MapControl, Region, SharedFlash, SharedRam};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// The 0..256 MiB view. While [`MapControl::xip`] holds, offsets below the flash size read the flash image and stores
/// there fail ([`EmuError::ReadOnlyStore`], Python `BadAccess`); otherwise it is DRAM at the same offset [C, Python
/// `Memory._region`]. One region for the whole 256 MiB so a word access across 0xffffff/0x1000000 behaves as in Python
/// once remapped.
///
/// A flash access that runs past the end of the image fails here; Python returns a short slice there [I: nothing in
/// the boot does it].
pub struct LowMemory {
    flash: SharedFlash,
    dram: SharedRam,
    control: MapControl,
}

impl LowMemory {
    /// A low-memory view over `flash` and `dram`.
    #[must_use]
    pub fn new(flash: SharedFlash, dram: SharedRam, control: MapControl) -> Self {
        Self { flash, dram, control }
    }

    fn in_flash(&self, offset: u32) -> bool {
        self.control.xip() && offset < crate::map::FLASH_SIZE
    }
}

impl Region for LowMemory {
    fn size(&self) -> u32 {
        crate::map::DRAM_SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        if self.in_flash(offset) {
            let bad = || EmuError::BadAccess { addr: Addr::new(offset), width };
            return self.flash.with(|f| width.read_le(f.get(offset as usize..)?)).ok_or_else(bad);
        }
        self.dram.read(offset, width)
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        if self.in_flash(offset) {
            return Err(EmuError::ReadOnlyStore(Addr::new(offset)));
        }
        self.dram.write(offset, width, value)
    }

    fn read_block(&self, offset: u32, out: &mut [u8]) -> EmuResult<()> {
        if self.in_flash(offset) {
            let at = offset as usize;
            return self
                .flash
                .with(|f| f.get(at..at + out.len()).map(|src| out.copy_from_slice(src)))
                .ok_or(EmuError::BadAccess { addr: Addr::new(offset), width: Width::Byte });
        }
        self.dram.read_block(offset, out)
    }
}
