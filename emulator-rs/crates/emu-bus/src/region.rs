//! The interface every mapped thing implements.

use emu_core::{EmuError, EmuResult, Width};

/// Something that answers loads and stores at offsets from its own base: memory, a register file, a device.
///
/// Reads take `&mut self` because a register read can have side effects (self-clearing bits, FIFO pops).
/// Implementations return errors, never panic.
pub trait Region {
    /// Size in bytes; valid offsets are `0..size()`.
    fn size(&self) -> u32;

    /// Loads a value of `width` at `offset`, zero-extended.
    ///
    /// # Errors
    /// Whatever the region refuses, usually [`EmuError::BadAccess`].
    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32>;

    /// Stores the low bytes of `value` at `offset`.
    ///
    /// # Errors
    /// Whatever the region refuses, for example [`EmuError::ReadOnlyStore`].
    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()>;

    /// Side-effect-free block read, for memories only (snapshot, state hash, `Memory.read`).
    ///
    /// # Errors
    /// The default refuses: registers and devices have no side-effect-free view.
    fn read_block(&self, _offset: u32, _out: &mut [u8]) -> EmuResult<()> {
        Err(EmuError::InvalidArgument("region has no block read".into()))
    }

    /// Block write, for memories only (restore, image load).
    ///
    /// # Errors
    /// The default refuses.
    fn write_block(&mut self, _offset: u32, _data: &[u8]) -> EmuResult<()> {
        Err(EmuError::InvalidArgument("region has no block write".into()))
    }
}
