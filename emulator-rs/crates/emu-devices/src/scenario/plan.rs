//! The resolved scenario: concrete RIU bytes, latches, paged windows and the timeline, ready to run. Built from the
//! spec by `builder`; contains no spec text except the names that go into the access log.

use crate::inputsignal::Tag;
use std::collections::BTreeMap;

/// Status every row carries, whatever the spec file says: the values are derived from firmware code, never measured.
pub const STATUS: &str = "proposed";

/// Status of a register the spec lists but the row gives no value: the plain latch answers (an assumption, not a row value).
pub const STATUS_LISTED: &str = "listed-latch";

/// Where a served byte came from, for the access log.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Origin {
    /// Spec register id (or a model-added name such as `capture.port2`).
    pub register: String,
    /// Scenario row id.
    pub row: String,
    /// Evidence tag of the spec entry.
    pub tag: Tag,
}

/// How a latch is acknowledged.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Ack {
    /// Write-1-to-clear: a store of ones clears those bits.
    ClearOnes,
    /// Any store with a bit of this mask set clears everything (the `0x4444` masked write of the event word).
    Masked(u32),
    /// A level: the bits stay while the source is present and every acknowledge is ignored (the event word
    /// `0x170264` is read by several pollers and a one-shot is eaten by the first). Only a cable pull drops them.
    Level,
}

/// A flag or event register: bits are set by the scenario (an arm) and cleared by the firmware's acknowledge.
#[derive(Clone, Debug)]
pub struct LatchDef {
    /// First byte.
    pub addr: u32,
    /// Width in bytes.
    pub size: u8,
    /// Acknowledge rule.
    pub ack: Ack,
    /// A separate byte the firmware acknowledges through (`0x170383`), if the register has one.
    pub ack_addr: Option<u32>,
    /// Origin index into [`Plan::origins`].
    pub origin: usize,
}

/// Bits set on a latch at the moment a phase starts.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Arm {
    /// Latch first byte.
    pub addr: u32,
    /// Bits set.
    pub bits: u32,
}

/// What changes at one instant: served bytes, armed latches.
#[derive(Clone, Debug, Default)]
pub struct Phase {
    /// `(byte, value, origin)` served from now on.
    pub bytes: Vec<(u32, u8, usize)>,
    /// Latches armed.
    pub arms: Vec<Arm>,
    /// Pending bits of every latch are dropped first (a cable pull loses the packets).
    pub clear_latches: bool,
    /// The machine detaches the DisplayPort overlay (source switch).
    pub detach_dp: bool,
}

/// The selected-page window of a `DisplayPort` receiver (`0x162710` selects, `0x16271c` says absent, `0x162720..` data).
#[derive(Clone, Debug, Default)]
pub struct PagedDef {
    /// The page-select byte (low nibble selects).
    pub select: u32,
    /// The packet-absent byte.
    pub absent: u32,
    /// Data bytes in window order.
    pub data: Vec<u32>,
    /// Packet bytes per page present in the row; other pages read absent.
    pub pages: BTreeMap<u8, Vec<u8>>,
    /// Origin of the absent byte (the data bytes use `origin + 1`).
    pub origin: usize,
}

/// A 16-bit register that moves between two values (a variable refresh rate source's vtotal).
#[derive(Clone, Copy, Debug)]
pub struct Varying {
    /// Low byte.
    pub addr: u32,
    /// Value on the first half period.
    pub base: u16,
    /// Value added on the second half period.
    pub delta: u16,
    /// Half period in ticks.
    pub half_period: u32,
    /// Origin index.
    pub origin: usize,
}

/// A resolved scenario.
#[derive(Clone, Debug, Default)]
pub struct Plan {
    /// Row ids selected, base first.
    pub rows: Vec<String>,
    /// Receiver the HDMI side applies to.
    pub rx: u32,
    /// Who set what.
    pub origins: Vec<Origin>,
    /// Latches.
    pub latches: Vec<LatchDef>,
    /// The paged window, if a `DisplayPort` row is selected.
    pub paged: Option<PagedDef>,
    /// Moving registers.
    pub varying: Vec<Varying>,
    /// Receiver bytes the spec lists (so strict mode accepts them) that no row gives a value: `(byte, origin)`.
    pub listed: Vec<(u32, usize)>,
    /// Served bytes of which only some bits are fixed (a register the firmware also writes, a pin register): the other
    /// bits read what the latch holds. `(byte, mask)`.
    pub masks: Vec<(u32, u8)>,
    /// Latch registers with a non-zero spec default: the byte reads the default until the firmware writes it.
    /// `(byte, value, origin)`.
    pub seeds: Vec<(u32, u8, usize)>,
    /// Constants of the `DisplayPort` receiver that a source switch drops together with the signal overlay.
    pub dp_bytes: Vec<u32>,
    /// State at tick 0.
    pub initial: Phase,
    /// `(tick, phase)` in tick order.
    pub schedule: Vec<(u32, Phase)>,
    /// Entries of the rows that name no register of the spec (not served), with the reason.
    pub ignored: Vec<String>,
}

impl Plan {
    /// Every byte the plan may serve (the strict table must treat these as modelled).
    #[must_use]
    pub fn owned(&self) -> Vec<u32> {
        let mut out: Vec<u32> = self.initial.bytes.iter().map(|b| b.0).collect();
        out.extend(self.schedule.iter().flat_map(|(_, p)| p.bytes.iter().map(|b| b.0)));
        for l in &self.latches {
            out.extend((0..u32::from(l.size)).map(|i| l.addr + i));
            out.extend(l.ack_addr);
        }
        if let Some(p) = &self.paged {
            out.push(p.absent);
            out.extend(p.data.iter().copied());
        }
        out.extend(self.varying.iter().flat_map(|v| [v.addr, v.addr + 1]));
        out.extend(self.listed.iter().map(|l| l.0));
        out.extend(self.seeds.iter().map(|l| l.0));
        out.sort_unstable();
        out.dedup();
        out
    }
}
