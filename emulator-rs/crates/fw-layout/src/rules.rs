//! Write classes and the rules for full-page programs, under one policy.

use crate::{
    FAST_MIN_BYTES, FLASH_SIZE, FREE_AREA, MODULE_AREA, PAGE, Policy, Range, SAFE_FROM, SECTOR, hazards, landing_page,
    sector_of,
};

/// How a sector may be written.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// Never.
    Refuse,
    /// Holds spans carried from the chip.
    LockedSpan,
    /// Written after every other sector.
    CommitLast,
    /// Ordinary.
    Open,
}

impl Kind {
    /// The name the journal uses.
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Self::Refuse => "refuse",
            Self::LockedSpan => "locked-span",
            Self::CommitLast => "commit-last",
            Self::Open => "open",
        }
    }
}

/// A sector's class; `reason` is set for [`Kind::Refuse`] only.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WriteClass {
    /// The class.
    pub kind: Kind,
    /// Why it is refused.
    pub reason: Option<String>,
}

fn refuse(reason: impl Into<String>) -> WriteClass {
    WriteClass { kind: Kind::Refuse, reason: Some(reason.into()) }
}

fn hits(sector: i64, range: &Range) -> bool {
    sector < range.end && sector.saturating_add(SECTOR) > range.start
}

/// `data[a..b]` as Python slices it (bounds clamped); `a` and `b` are not negative.
fn clamped(data: &[u8], a: i64, b: i64) -> &[u8] {
    let at = |v: i64| usize::try_from(v).map_or(0, |v| v.min(data.len()));
    data.get(at(a)..at(b).max(at(a))).unwrap_or_default()
}

/// A policy with the derived tables `layout.py` builds at import.
#[derive(Debug, Clone)]
pub struct Layout {
    /// The policy.
    pub policy: Policy,
    /// Policy refuse ranges, then one 64 KB block per hazard opcode.
    pub protected: Vec<Range>,
}

impl Layout {
    /// Build the tables.
    #[must_use]
    pub fn new(policy: Policy) -> Self {
        let mut protected = policy.refuse.clone();
        protected.extend(hazards(0x94).into_iter().map(|(a2, why)| {
            let start = i64::from(a2) << 16;
            let label = format!("a program here that loses its 02 byte starts with {a2:#04x}, {why}");
            Range { start, end: start + 0x1_0000, label }
        }));
        Self { policy, protected }
    }

    /// A refuse range that a locked span supersedes when locked spans are enabled.
    fn superseded(&self, range: &Range) -> bool {
        self.policy.refuse.contains(range)
            && self.policy.locked_span.iter().any(|l| range.start <= l.start && l.end <= range.end)
    }

    /// How the 4 KB sector at `sector` may be written. `images` are `(chip, target)`.
    #[must_use]
    pub fn write_class(&self, sector: i64, images: Option<(&[u8], &[u8])>, locked_span: bool) -> WriteClass {
        for range in &self.protected {
            if locked_span && self.superseded(range) {
                continue;
            }
            if hits(sector, range) {
                return refuse(range.label.clone());
            }
        }
        if sector < 0 || sector.saturating_add(SECTOR) > FLASH_SIZE {
            return refuse("outside the chip");
        }
        let mut kind = Kind::Open;
        if !locked_span {
            return WriteClass { kind, reason: None };
        }
        for range in self.policy.locked_span.iter().filter(|r| hits(sector, r)) {
            kind = Kind::LockedSpan;
            if let Some((chip, target)) = images {
                let (a, b) = (sector.max(range.start), (sector + SECTOR).min(range.end));
                if clamped(chip, a, b) != clamped(target, a, b) {
                    return refuse(format!(
                        "the target changes {a:#x}-{b:#x}, a locked span ({}): carried from the chip, never rewritten",
                        range.label
                    ));
                }
            }
        }
        if self.policy.commit_last.iter().any(|r| hits(sector, r)) {
            kind = Kind::CommitLast;
        }
        WriteClass { kind, reason: None }
    }

    /// Why the sector must not be erased, or `None`.
    #[must_use]
    pub fn protected_reason(&self, sector: i64, locked_span: bool) -> Option<String> {
        self.write_class(sector, None, locked_span).reason
    }

    /// True if a full-page program at `address` must not be sent as one command: its lost-a2 landing page lies in
    /// a sector that overlaps a refuse, locked-span or commit-last range.
    #[must_use]
    pub fn landing_hazard(&self, address: i64) -> bool {
        let start = sector_of(landing_page(address));
        let p = &self.policy;
        p.refuse.iter().chain(&p.locked_span).chain(&p.commit_last).any(|r| hits(start, r))
    }

    /// Why a program of `length` bytes at `address` may not be one command, from the address alone.
    #[must_use]
    pub fn full_page_refusal(&self, address: i64, length: i64) -> Option<String> {
        if address.rem_euclid(PAGE) != 0 || !(FAST_MIN_BYTES..=PAGE).contains(&length) {
            return Some("a full-page program is 2-256 bytes at a 256-byte aligned address".to_owned());
        }
        if address < SAFE_FROM || sector_of(address) == MODULE_AREA {
            return Some(format!("below {SAFE_FROM:#x}, or the module sector: one byte per command"));
        }
        if let Some(reason) = self.protected_reason(sector_of(address), false) {
            return Some(reason);
        }
        let landing = landing_page(address);
        (landing < FREE_AREA).then(|| format!("a lost a2 byte would program {landing:#x}, which is firmware"))
    }
}
