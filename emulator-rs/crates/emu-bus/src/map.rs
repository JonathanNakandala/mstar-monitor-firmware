//! The address map the boot code sees, copied from the reference emulator's `memory`. All of it is an assumption
//! except where the Python docs say otherwise [I].

use emu_core::Addr;

/// Flash size: 16 MiB.
pub const FLASH_SIZE: u32 = 0x0100_0000;
/// DRAM size: 256 MiB (the application uses addresses up to about 0x0efc2000).
pub const DRAM_SIZE: u32 = 0x1000_0000;
/// Uncached DRAM alias base (the application ORs 0x80000000 in at 0x2b041a).
pub const UNCACHED: Addr = Addr::new(0x8000_0000);
/// Hardware register space base.
pub const MMIO: Addr = Addr::new(0xa000_0000);
/// Hardware register space size.
pub const MMIO_SIZE: u32 = 0x0100_0000;
/// On-chip SRAM base.
pub const SRAM: Addr = Addr::new(0xb000_0000);
/// On-chip SRAM size.
pub const SRAM_SIZE: u32 = 0x1_0000;
/// Flash window used by stage 2.
pub const WINDOW: Addr = Addr::new(0xc000_0000);
/// DRAM and SRAM start with this byte so that nothing can rely on zeros.
pub const FILL: u8 = 0x5a;
