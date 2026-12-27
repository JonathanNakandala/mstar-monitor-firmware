//! DRAM shared between the low-memory view and the uncached alias.

use crate::{Ram, Region};
use emu_core::{EmuResult, Width};
use std::cell::RefCell;
use std::rc::Rc;

/// A [`Ram`] that several mappings share: the physical DRAM is seen at 0 (once the loader remaps), at 0x80000000 and
/// by the DMA engine. Single-threaded by design (`Rc`): the emulator core runs on one thread [I].
#[derive(Clone, Debug)]
pub struct SharedRam(Rc<RefCell<Ram>>, Rc<RefCell<Option<Vec<HwAccess>>>>);

/// One access a hardware engine made to DRAM, noted for the data-cache checker (`emu-machine` `dcache`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct HwAccess {
    /// The engine (`bdma`, `ge`, `ldm-dma`).
    pub by: &'static str,
    /// True if the engine stored.
    pub write: bool,
    /// Physical DRAM address.
    pub start: u32,
    /// Length in bytes.
    pub len: u32,
}

impl SharedRam {
    /// Wraps `ram`.
    #[must_use]
    pub fn new(ram: Ram) -> Self {
        Self(Rc::new(RefCell::new(ram)), Rc::default())
    }

    /// Starts or stops noting hardware accesses (off by default; on keeps what is already noted).
    pub fn set_hw_log(&self, on: bool) {
        let mut log = self.1.borrow_mut();
        match (on, log.is_some()) {
            (true, false) => *log = Some(Vec::new()),
            (false, _) => *log = None,
            _ => {}
        }
    }

    /// True while hardware accesses are noted.
    #[must_use]
    pub fn hw_logging(&self) -> bool {
        self.1.borrow().is_some()
    }

    /// An engine reports an access; nothing happens while the log is off.
    pub fn note_hw(&self, access: HwAccess) {
        if let Some(log) = self.1.borrow_mut().as_mut() {
            log.push(access);
        }
    }

    /// The accesses noted since the last call.
    #[must_use]
    pub fn take_hw(&self) -> Vec<HwAccess> {
        self.1.borrow_mut().as_mut().map(std::mem::take).unwrap_or_default()
    }

    /// Runs `f` with the memory borrowed. The borrow is released on return; `f` must not call back into the bus.
    pub fn with<R>(&self, f: impl FnOnce(&mut Ram) -> R) -> R {
        f(&mut self.0.borrow_mut())
    }
}

impl Region for SharedRam {
    fn size(&self) -> u32 {
        self.0.borrow().size()
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        self.0.borrow_mut().read(offset, width)
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        self.0.borrow_mut().write(offset, width, value)
    }

    fn read_block(&self, offset: u32, out: &mut [u8]) -> EmuResult<()> {
        self.0.borrow().read_block(offset, out)
    }

    fn write_block(&mut self, offset: u32, data: &[u8]) -> EmuResult<()> {
        self.0.borrow_mut().write_block(offset, data)
    }
}
