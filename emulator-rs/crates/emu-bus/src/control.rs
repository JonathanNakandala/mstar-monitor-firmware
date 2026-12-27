//! The three switches the register layer flips on the memory map.

use std::cell::Cell;
use std::rc::Rc;

/// Shared handle to the memory-map switches. Cloning gives another
/// handle to the same switches: the map reads them, the remap rule in the register layer writes them.
#[derive(Clone, Debug)]
pub struct MapControl {
    xip: Rc<Cell<bool>>,
    window_on: Rc<Cell<bool>>,
    window_mask: Rc<Cell<u32>>,
}

impl MapControl {
    /// Boot state: flash executes in place, window off, window decodes all 24 offset bits [I].
    #[must_use]
    pub fn new() -> Self {
        Self {
            xip: Rc::new(Cell::new(true)),
            window_on: Rc::new(Cell::new(false)),
            window_mask: Rc::new(Cell::new(crate::map::FLASH_SIZE - 1)),
        }
    }

    /// True while 0..16 MiB is flash (before the loader remaps it to DRAM).
    #[must_use]
    pub fn xip(&self) -> bool {
        self.xip.get()
    }

    /// Switches execute-in-place on or off.
    pub fn set_xip(&self, on: bool) {
        self.xip.set(on);
    }

    /// True while flash is readable at 0xc0000000.
    #[must_use]
    pub fn window_on(&self) -> bool {
        self.window_on.get()
    }

    /// Switches the flash window on or off.
    pub fn set_window_on(&self, on: bool) {
        self.window_on.set(on);
    }

    /// Offset bits the window decodes.
    #[must_use]
    pub fn window_mask(&self) -> u32 {
        self.window_mask.get()
    }

    /// Sets the window decode mask (a smaller mask models a window that wraps).
    pub fn set_window_mask(&self, mask: u32) {
        self.window_mask.set(mask);
    }
}

impl Default for MapControl {
    fn default() -> Self {
        Self::new()
    }
}
