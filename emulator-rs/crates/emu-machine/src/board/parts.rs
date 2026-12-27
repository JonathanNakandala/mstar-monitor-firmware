//! Smaller profile groups: hook addresses, the DMA engine's behaviour, devices and scratch RAM windows.

/// Addresses of the stock routines the machine replaces or watches.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Hooks {
    /// Busy delay in microseconds (skipped).
    pub delay_busy: Option<u32>,
    /// Millisecond delay (skipped, virtual time advanced).
    pub delay_ms: Option<u32>,
    /// Assert trap.
    pub assert_trap: Option<u32>,
    /// Flash read routine (recorded).
    pub flash_read: Option<u32>,
    /// First call of each pass of the main loop.
    pub main_loop: Option<u32>,
    /// The routine that never returns when there is no video signal ([`crate::Session`] makes it return).
    pub standby: Option<u32>,
    /// `(8051 XDATA address) -> byte` over the PM bridge; [`crate::Session`] answers the key byte there.
    pub pm_read: Option<u32>,
    /// The XDATA address of the key byte the standby CPU publishes (needed with `pm_read`).
    pub pm_key_xdata: Option<u32>,
    /// The module entry the stock code calls with the user module (recorded by [`crate::Session`]).
    pub module_load: Option<u32>,
    /// The spin loop of the firmware's timed delay, which the tick interrupt ends. While a key is held the Samsung key
    /// handler calls that delay over and over, so a key script returns there to post the release
    /// ([`crate::Session::pass_to_release_wait`]).
    pub key_release_wait: Option<u32>,
    /// `(XDATA address, byte)` the standby CPU would answer through `pm_read` where the board has no PM model; the key
    /// byte address is answered from the key cell, not from here.
    pub pm_xdata: Vec<(u32, u8)>,
}

/// The BDMA engine's board-specific behaviour.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Dma {
    /// Modes accepted as documented no-ops: they read nothing, move nothing and complete.
    pub noop_modes: Vec<u32>,
    /// Flash ranges `[start, end)` whose bytes a flash-to-DRAM copy replaces with zeros (Secure R2).
    pub withheld: Vec<(u32, u32)>,
    /// Id of the partition the board's boot path loads or hands to a helper (text, for the record; never opened).
    /// Dell/HP/LG: the Secure R2 partition [C]. KTC/GP27U: `010f`, whose handshake is a mailbox hello plus a bit-banged
    /// I2C download, not a Secure R2 exchange. Formerly `r2_partition` (still accepted as a JSON key).
    pub boot_blob_partition: String,
    /// Partition ids (from the image's partition table) whose flash range is withheld as well; for boards where the
    /// partition moves from build to build ([`Board::withheld_ranges`]).
    pub withheld_partitions: Vec<u16>,
    /// Mask applied to every BDMA destination address (`None`: none). The LG-layout applications set bit 31 (an
    /// uncached alias of DRAM [I]).
    pub destination_mask: Option<u32>,
}

/// A device the board has or lacks, for the monitor tracker link.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Device {
    /// Id, unique in the profile.
    pub id: String,
    /// Kind (`dram-controller`, `dma`, `timer`, `interrupt`, `pm8051`, `ddc`, `panel`, `usb-hub`, ...).
    pub kind: String,
    /// Register base, if it has one.
    pub base: Option<u32>,
    /// Whether the board has it at all (`None`: unknown).
    pub present: Option<bool>,
    /// The `monitors.json` category (and optional name) that describes the part, never a copy of its facts.
    pub component: Option<String>,
    /// Which emulator model serves it (`model` name, or empty when none).
    pub model: String,
}

/// A scratch RAM window the board's application touches (a device model not written yet; reads return what was written,
/// `fill` before that).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MemoryWindow {
    /// Base address.
    pub base: u32,
    /// Size in bytes.
    pub size: u32,
    /// Initial byte.
    pub fill: u8,
}
