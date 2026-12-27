//! The flash window at 0xc0000000 used by stage 2.

use crate::{MapControl, Region, SharedFlash};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// Flash readable at 0xc0000000 while [`MapControl::window_on`] holds. The offset is masked with
/// [`MapControl::window_mask`] (all 24 bits is an assumption [I]; a smaller mask makes the window wrap). Stores fail.
/// While off, every access is a `BadAccess`.
pub struct FlashWindow {
    flash: SharedFlash,
    control: MapControl,
}

impl FlashWindow {
    /// A window onto `flash`.
    #[must_use]
    pub fn new(flash: SharedFlash, control: MapControl) -> Self {
        Self { flash, control }
    }

    fn bad(offset: u32, width: Width) -> EmuError {
        EmuError::BadAccess { addr: Addr::new(offset), width }
    }
}

impl Region for FlashWindow {
    fn size(&self) -> u32 {
        crate::map::FLASH_SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        if !self.control.window_on() {
            return Err(Self::bad(offset, width));
        }
        let at = (offset & self.control.window_mask()) as usize;
        self.flash.with(|f| width.read_le(f.get(at..)?)).ok_or_else(|| Self::bad(offset, width))
    }

    fn write(&mut self, offset: u32, width: Width, _value: u32) -> EmuResult<()> {
        if self.control.window_on() {
            Err(EmuError::ReadOnlyStore(Addr::new(offset)))
        } else {
            Err(Self::bad(offset, width))
        }
    }
}
