//! The flash chip, shared by the low-memory view, the flash window and the DMA engine, and replaceable under a running
//! machine.

use crate::map::FLASH_SIZE;
use emu_core::{EmuError, EmuResult};
use std::cell::RefCell;
use std::rc::Rc;

/// A 16 MiB flash image behind a shared cell. Single-threaded by design, like [`crate::SharedRam`].
#[derive(Clone, Debug)]
pub struct SharedFlash(Rc<RefCell<Rc<[u8]>>>);

impl SharedFlash {
    /// Wraps an image of any length (the caller checks it; [`crate::MemoryMap::new`] insists on 16 MiB).
    #[must_use]
    pub fn new(image: Vec<u8>) -> Self {
        Self(Rc::new(RefCell::new(image.into())))
    }

    /// Runs `f` on the current image. The borrow is released on return.
    pub fn with<R>(&self, f: impl FnOnce(&[u8]) -> R) -> R {
        f(&self.0.borrow())
    }

    /// Image length in bytes.
    #[must_use]
    pub fn len(&self) -> usize {
        self.0.borrow().len()
    }

    /// True for an empty image.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.0.borrow().is_empty()
    }

    /// The current image (a cheap clone of the shared bytes; it does not follow a later [`SharedFlash::replace`]).
    #[must_use]
    pub fn image(&self) -> Rc<[u8]> {
        Rc::clone(&self.0.borrow())
    }

    /// Swaps the chip for another 16 MiB image.
    ///
    /// # Errors
    /// `InvalidImage` if it is not 16 MiB (nothing changes).
    pub fn replace(&self, image: &[u8]) -> EmuResult<()> {
        if image.len() != FLASH_SIZE as usize {
            return Err(EmuError::InvalidImage(format!("the flash image must be 16 MiB, got {} bytes", image.len())));
        }
        *self.0.borrow_mut() = image.into();
        Ok(())
    }
}
