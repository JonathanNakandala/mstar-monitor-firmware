//! The types around the engine: memory access, log entries.

use emu_core::EmuResult;

/// Which memory a transfer reads from.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DmaSpace {
    /// The 16 MiB flash image.
    Flash,
    /// DRAM.
    Dram,
}

/// What the engine can see of the machine's memory.
pub trait DmaMemory {
    /// Size in bytes of `space`.
    fn len(&self, space: DmaSpace) -> u64;
    /// Copies `out.len()` bytes from `space` at `offset`.
    ///
    /// # Errors
    /// If the range is not readable.
    fn read(&self, space: DmaSpace, offset: u32, out: &mut [u8]) -> EmuResult<()>;
    /// Stores into DRAM at `offset`.
    ///
    /// # Errors
    /// If the range is not writable.
    fn write_dram(&mut self, offset: u32, data: &[u8]) -> EmuResult<()>;
}

/// What an engine run did.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DmaKind {
    /// Part of a flash-sourced copy was replaced by zeros (`source` and `length` are the withheld part).
    Withheld,
    /// A copy: `value` is the destination.
    Copy,
    /// A CRC: `value` is the result.
    Crc,
}

/// One log entry: `(what, source, destination or result, length)`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DmaLog {
    /// Kind of entry.
    pub kind: DmaKind,
    /// Source offset.
    pub source: u32,
    /// Destination for copies, CRC result for CRCs.
    pub value: u32,
    /// Length in bytes.
    pub length: u32,
}
