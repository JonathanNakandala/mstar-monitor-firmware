//! Per-board profiles (schema `emu.board/1`): everything the machine assumed about one monitor board, as data.
//!
//! A profile names the board, says how to recognise its flash image, and carries the constants the boot depends on
//! (milestone and hook addresses, the tick handler, the DMA engine's withheld ranges and no-op modes, fixed-read status
//! registers, the register table to use) with a status per group (measured, learned, proposed). The Dell UP2718Q profile
//! reproduces the former hard-coded constants exactly.
//! Files: `parse` (JSON to [`Board`]), `json` (typed field access), `load` (files, padding, table), `detect` (auto-selection), `registry` (embedded
//! profiles).

mod builds;
mod delivery;
mod detect;
mod events;
mod events_ddc;
mod events_seq;
mod extends;
mod folder;
mod found;
mod harness;
mod json;
mod load;
mod parse;
mod parse_parts;
mod partitions;
mod parts;
pub(crate) mod pm_peer;
pub(crate) mod pm_peer_ack;
mod pm_xdata;
mod quirks;
mod registry;
mod resolve;
mod stacks;

pub use builds::{Build, Region};
pub use delivery::Delivery;
pub use detect::{Decision, Match, detect};
pub use events::{Cited, Effect, EventDef, Events, KeyOp, Mode, Order, SIGNAL_SETS};
pub use events_ddc::{DdcRx, RegValue};
pub use events_seq::After;
pub use harness::Harness;
pub use parse::SCHEMA;
pub use parts::{Device, Dma, Hooks, MemoryWindow};
pub use quirks::{OsdStart, Quirk, RamPatch};
pub use registry::{DELL_ID, GENERIC_ID, embedded, embedded_ids};

use std::collections::BTreeMap;
use std::path::PathBuf;

/// How well a group of fields is established.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Status {
    /// Seen on hardware or in the vendor firmware.
    Measured,
    /// Produced by an emulator learn run on the board's own image; not checked against hardware.
    Learned,
    /// A design choice or a guess, to be checked.
    Proposed,
    /// Assumed about an unknown board (`generic-mstar`): nothing supports it for any particular monitor.
    Guess,
}

impl Status {
    /// The word used in the JSON.
    #[must_use]
    pub const fn word(self) -> &'static str {
        match self {
            Self::Measured => "measured",
            Self::Learned => "learned",
            Self::Proposed => "proposed",
            Self::Guess => "guess",
        }
    }
}

/// One byte-string check of the identity rule.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Check {
    /// Flash offset.
    pub at: u32,
    /// Bytes that must be there.
    pub bytes: Vec<u8>,
}

/// How to recognise the board from a flash image.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Identify {
    /// Flash offset of the image descriptor (Dell 0x10000, 27GL850 0x11000).
    pub descriptor_offset: u32,
    /// Flash offset of the partition table.
    pub partition_table_offset: u32,
    /// All of these must match (an empty list never matches; only a `guess` identity may have one).
    pub checks: Vec<Check>,
}

/// Flash geometry.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct FlashGeometry {
    /// Chip size in bytes (the emulator builds a 16 MiB map).
    pub size: u32,
    /// Shortest dump accepted: an image from this length up to (not including) `size` is padded with `fill`.
    pub present: u32,
    /// Byte the missing tail is filled with (an erased chip reads 0xFF).
    pub fill: u8,
    /// The profile accepts only images shorter than `size` (flash prefixes such as update images); a full-size dump
    /// is not this profile's. Default false.
    pub prefix_only: bool,
}

/// The register table the board uses.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct RegisterTable {
    /// Table file: a repository path, or relative to the profile file / `emulator-rs/data/boards`.
    pub file: String,
    /// Further tables added on top of `file` (a board's own delta over its `SoC`'s shared table): addresses are added,
    /// a wider access widens the entry. Same path rules as `file`.
    pub extra: Vec<String>,
    /// How the table was made.
    pub status: Option<Status>,
}

/// Phase entry addresses (`None`: the board has no such milestone).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Boot {
    /// Reset address of the AEON core.
    pub reset: u32,
    /// Second stage entry.
    pub stage2: Option<u32>,
    /// Prefix entry.
    pub prefix: Option<u32>,
    /// Application milestone.
    pub app_entry: Option<u32>,
    /// Prefix address of the `j` into the application startup; when set, `app_entry` is read from the image
    /// ([`Board::for_image`]) because the application moves in every build.
    pub app_entry_from_prefix: Option<u32>,
}

/// Timer interrupt delivery.
#[derive(Clone, Copy, Default, PartialEq, Eq)]
pub struct Interrupt {
    /// Handler address; `None` delivers no tick at all (the board's ISR is not known).
    pub handler: Option<u32>,
    /// The application's tick counter word; `None` disables virtual-time helpers.
    pub tick_word: Option<u32>,
    /// SR bit that must be set for a tick to be delivered.
    pub sr_mask: u32,
    /// Instructions per tick event.
    pub instructions_per_tick: u64,
    /// Return address of the nested handler call.
    pub return_address: u32,
    /// Instruction budget of one handler call.
    pub budget: u64,
    /// Tick delivery mode: nested call (default) or the executor's vector 5.
    pub delivery: Delivery,
}

/// A board profile.
#[derive(Clone, Debug)]
pub struct Board {
    /// Board id (`dell-up2718q`).
    pub id: String,
    /// Display name.
    pub name: String,
    /// The `mstarfw` family profile id.
    pub family: String,
    /// The `SoC` name (`MST9U4`, `MST9U5`).
    pub soc: String,
    /// The `monitors.json` monitor id this board's components live under.
    pub monitor: String,
    /// Identity rule.
    pub identify: Identify,
    /// Flash geometry.
    pub flash: FlashGeometry,
    /// Register table.
    pub registers: RegisterTable,
    /// Milestones.
    pub boot: Boot,
    /// Tick delivery.
    pub interrupt: Interrupt,
    /// Hook addresses.
    pub hooks: Hooks,
    /// DMA engine.
    pub dma: Dma,
    /// Status registers that always read one value: `(address, value)`.
    pub fixed_reads: Vec<(u32, u32)>,
    /// Devices.
    pub devices: Vec<Device>,
    /// Scratch RAM windows (`memory_windows` of the JSON).
    pub memory_windows: Vec<MemoryWindow>,
    /// The harness group, only on a synthetic bare-program board.
    pub harness: Option<Harness>,
    /// Named input and source events (`events` of the JSON); empty when the profile has none.
    pub events: Events,
    /// Per-board quirks (`quirks` of the JSON); emulated RAM only, never an image.
    pub quirks: Vec<Quirk>,
    /// The firmware's stacks (`stack` of the JSON); `None` when the profile names none.
    pub stack: Option<crate::stack::StackConfig>,
    /// Status of each field group by name.
    pub statuses: BTreeMap<String, Status>,
    /// The embedded profile this one extends (`extends` of the JSON; the merge is already done).
    pub extends: Option<String>,
    /// Per-build overrides (`builds` of the JSON), see [`Board::for_image`].
    pub builds: Vec<Build>,
    /// The build [`Board::for_image`] applied, if any.
    pub build_id: Option<String>,
    pub(crate) raw: serde_json::Value,
    pub(crate) embedded_table: Option<&'static str>,
    pub(crate) base_dir: Option<PathBuf>,
    pub(crate) in_folder: bool,
}

impl Board {
    /// The status of a group (`registers`, `boot`, `interrupt`, `hooks`, `dma`, `fixed_reads`).
    #[must_use]
    pub fn status(&self, group: &str) -> Option<Status> {
        self.statuses.get(group).copied()
    }

    /// The Dell UP2718Q profile (the former hard-coded model).
    ///
    /// # Errors
    /// `InvalidArgument` if the embedded profile does not parse (a test keeps that from happening).
    pub fn dell() -> emu_core::EmuResult<Self> {
        embedded(DELL_ID)
    }

    /// The `osd_start` quirk of the board: its id and the presses.
    #[must_use]
    pub fn osd_start(&self) -> Option<(&str, &OsdStart)> {
        self.quirks.iter().find_map(|q| q.start.as_ref().map(|s| (q.id.as_str(), s)))
    }

    /// The same board with no quirk applied (the unmodified model, e.g. to see where a boot parks without them).
    #[must_use]
    pub fn without_quirks(mut self) -> Self {
        self.quirks.clear();
        // Also from the merged profile and the build overlays, or `for_image` would bring them back.
        if let Some(top) = self.raw.as_object_mut() {
            top.remove("quirks");
        }
        for b in &mut self.builds {
            if let Some(o) = b.overlay.as_object_mut() {
                o.remove("quirks");
            }
        }
        self
    }

    /// The directory a relative register table path is resolved against (profiles loaded from a file).
    #[must_use]
    pub fn base_dir(&self) -> Option<&std::path::Path> {
        self.base_dir.as_deref()
    }

    /// The register table text if it is embedded in the binary.
    #[must_use]
    pub fn embedded_table(&self) -> Option<&'static str> {
        self.embedded_table
    }

    /// The address whose first execution starts `phase` on this board (`None`: stage 1, or the board has no such
    /// milestone).
    #[must_use]
    pub fn phase_entry(&self, phase: crate::consts::Phase) -> Option<u32> {
        use crate::consts::Phase;
        match phase {
            Phase::Stage1 => None,
            Phase::Stage2 => self.boot.stage2,
            Phase::Prefix => self.boot.prefix,
            Phase::App => self.boot.app_entry,
        }
    }
}
