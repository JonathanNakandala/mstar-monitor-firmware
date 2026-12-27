//! Memory and bus: the [`Region`] trait, concrete memories ([`Ram`], [`Rom`]), the plain-latch register file
//! ([`LatchRegion`]) and the [`Bus`] that maps regions into the 32-bit address space.
//!
//! Layout constants mirror the reference emulator's `memory` (see [`map`]). Data is little-endian. Caches, the write
//! buffer and write protection are not modelled: a store is seen at once by every later fetch and load [C].
//! It also has the XIP/DRAM switch, the uncached alias, the flash window and the
//! register-behaviour layer (read-only, self-clearing, after-lock) on top of these pieces.

mod bits;
mod bus;
mod control;
mod documented;
mod flash;
mod latch;
pub mod map;
mod memory_map;
mod ram;
mod regfile;
mod regfile_fast;
mod regfile_probe;
mod region;
pub mod rules;
mod shared;
mod strict;
mod table;
mod window;
mod xc;
mod xip;

pub use bits::RegBits;
pub use bus::{Bus, RegionId};
pub use control::MapControl;
pub use documented::{Documented, DocumentedData};
pub use flash::SharedFlash;
pub use latch::LatchRegion;
pub use memory_map::MemoryMap;
pub use ram::{Ram, Rom};
pub use regfile::{MmioPort, RegisterFile};
pub use regfile_probe::RegProbe;
pub use region::Region;
pub use shared::{HwAccess, SharedRam};
pub use strict::StrictMode;
pub use table::{Access, Entry, Kind, StrictTable};
pub use window::FlashWindow;
pub use xc::{LatchView, XC_BANK, XC_BANK_END, XcLatch};
pub use xip::LowMemory;
