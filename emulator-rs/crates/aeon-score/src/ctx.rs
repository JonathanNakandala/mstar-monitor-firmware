//! The scoring context: one board resolved from the target layers, with the data every rule reads (tiers, shapes,
//! bans, SPR list, MMIO windows). Nothing here defaults to a board; the caller names it.

use std::path::Path;

use aeon_confidence::{Confidence, Tier};
use aeon_target::{Evidence, Known, MmioWindow, SprEntry, TargetSet, TierSource};
use sha2::{Digest, Sha256};

/// Everything the rules read for one board.
pub struct Ctx {
    /// Board id.
    pub board: String,
    /// The per-form confidence table.
    pub conf: Confidence,
    /// Where tiers come from and the cap.
    pub source: TierSource,
    /// MMIO windows (SoC, then board).
    pub windows: Vec<MmioWindow>,
    /// The core's SPR list (empty: every SPR counts as a side effect).
    pub sprs: Vec<SprEntry>,
    /// The link register number (`u8::MAX`: unknown, so no `jr` counts as a return).
    pub link: u8,
    /// SHA-256 of the confidence file in use.
    pub tiers_hash: String,
    /// Lines the target loader says a tool must print (inherited or capped evidence).
    pub warnings: Vec<String>,
    /// Ids of facts the scorer needed that the layers leave unknown (`sprs-unknown`, `mmio-windows-unknown`).
    pub unknowns: Vec<String>,
}

/// Lower-case hex SHA-256.
#[must_use]
pub fn sha256_hex(bytes: &[u8]) -> String {
    use std::fmt::Write;
    Sha256::digest(bytes).iter().fold(String::new(), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}

fn reg_number(name: &str) -> Option<u8> {
    name.strip_prefix('r')?.parse().ok()
}

impl Ctx {
    /// Load a board from the repository at `root`.
    ///
    /// # Errors
    /// An unknown or malformed board, a missing confidence file, or an unreadable layer.
    pub fn load(root: &Path, board: &str) -> Result<Self, String> {
        let target = TargetSet::open(root).resolve(board, None).map_err(|e| e.to_string())?;
        let conf = target.confidence().map_err(|e| e.to_string())?;
        let file = target.tier_source.core_file.require("confidence_file").map_err(|e| e.to_string())?;
        let bytes = emu_core::dump::read(root.join(file)).map_err(|e| format!("{file}: {e}"))?;
        let mut unknowns = Vec::new();
        let sprs = match &target.core.sprs {
            Known::Known(list) => list.clone(),
            Known::Unknown => {
                unknowns.push("sprs-unknown".to_owned());
                Vec::new()
            }
        };
        let windows = target.mmio_windows();
        if windows.is_empty() {
            unknowns.push("mmio-windows-unknown".to_owned());
        }
        let links: Vec<u8> = target.core.abi_variants.values().filter_map(|a| reg_number(&a.link_register)).collect();
        let link = match (&target.abi, links.split_first()) {
            (Known::Known(a), _) => reg_number(&a.link_register),
            (Known::Unknown, Some((first, rest))) if rest.iter().all(|l| l == first) => Some(*first),
            _ => None,
        };
        Ok(Self {
            board: board.to_owned(),
            windows,
            warnings: target.warnings(),
            conf,
            source: target.tier_source.clone(),
            sprs,
            link: link.unwrap_or(u8::MAX),
            tiers_hash: sha256_hex(&bytes),
            unknowns,
        })
    }

    /// Tier of a mnemonic on this board (a vendor alias takes its target's tier; a name not in the table is T4).
    #[must_use]
    pub fn tier(&self, mnemonic: &str) -> Tier {
        let name = self.conf.alias_target(mnemonic).unwrap_or(mnemonic);
        self.source.tier_of(&self.conf, name)
    }

    /// True when the board has no tier evidence of its own (its tiers are capped or borrowed).
    #[must_use]
    pub fn tiers_unverified(&self) -> bool {
        self.source.mode != Evidence::Own
    }
}
