//! Addresses and constants of the Python `machine.py` (the stock boot of the Dell UP2718Q firmware) [C].

/// AEON reset address; how the chip gets there from the 8051 stub is not modelled.
pub const RESET: u32 = 0x100;
/// Stage 2 entry (the loader copied to 0x01000000).
pub const STAGE2: u32 = 0x0100_0100;
/// Prefix entry.
pub const PREFIX_ENTRY: u32 = 0x20_0100;
/// Application entry.
pub const APP_ENTRY: u32 = 0x29_DD5B;
/// What the tick vector calls; dispatches entry 0 of the handler table.
pub const TICK_HANDLER: u32 = 0x2D_F175;
/// The counter the tick interrupt increments.
pub const TICK_WORD: u32 = 0x48_3770;
/// Virtual time: instructions per tick event (the real chip runs far more per millisecond).
pub const INSTRUCTIONS_PER_TICK: u64 = 2000;
/// `OpenRISC` SR[TEE]; assumed to mean the same here [I].
pub const SR_TICK_ENABLE: u32 = 0x2;
/// The return address of the tick handler; running reaches it when the handler is done.
pub const RETURN_FROM_INTERRUPT: u32 = 0x0FFF_FFF0;
/// The first call of each pass of the main loop.
pub const MAIN_LOOP: u32 = 0x26_4BC1;
/// Stock delay: r3 microseconds in a calibrated loop (skipped).
pub const DELAY_BUSY: u32 = 0x2B_03A3;
/// Stock delay: r3 milliseconds polling the tick counter (skipped, virtual time advanced).
pub const DELAY_MS: u32 = 0x2B_056B;
/// `assert(file string, line)`: prints and then loops at 0x2df991.
pub const ASSERT: u32 = 0x2D_F974;
/// `(flash offset, RAM destination, length)`.
pub const FLASH_READ: u32 = 0x29_E212;
/// The stock flash driver believes the 16 MiB chip is an 8 MiB Macronix part [C].
pub const STOCK_FLASH_LIMIT: u32 = 0x80_0000;
/// Instruction budget of one tick handler.
pub const TICK_BUDGET: u64 = 100_000;
/// Least instruction budget of a handler run for an interrupt-controller source. Such a handler may do a picture's work:
/// the Dell XC interrupt runs `ld_tick`, about 260,000 instructions with a frame calculation.
pub const IRQ_BUDGET: u64 = 2_000_000;
/// Default instruction limit of a run (`scenarios.BOOT_LIMIT`).
pub const BOOT_LIMIT: u64 = 600_000_000;
/// Flash offset of the image descriptor (`fwtool.layout.DESCRIPTOR`).
pub const DESCRIPTOR: usize = mstar_image::DESCRIPTOR_OFFSET;

/// A boot phase label, as `PHASES` of the Python machine names them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Phase {
    /// The 8051-started loader (no hook; the initial phase).
    Stage1,
    /// The second stage, entered at [`STAGE2`].
    Stage2,
    /// The prefix, entered at [`PREFIX_ENTRY`].
    Prefix,
    /// The application, entered at [`APP_ENTRY`].
    App,
}

impl Phase {
    /// The label used by the register layer and the reference emulator files.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Stage1 => "stage1",
            Self::Stage2 => "stage2",
            Self::Prefix => "prefix",
            Self::App => "app",
        }
    }

    /// The address whose first execution starts this phase (`None` for stage 1).
    #[must_use]
    pub const fn entry(self) -> Option<u32> {
        match self {
            Self::Stage1 => None,
            Self::Stage2 => Some(STAGE2),
            Self::Prefix => Some(PREFIX_ENTRY),
            Self::App => Some(APP_ENTRY),
        }
    }
}

/// The phase entries in Python `PHASES` order.
pub const PHASES: [Phase; 3] = [Phase::Stage2, Phase::Prefix, Phase::App];
