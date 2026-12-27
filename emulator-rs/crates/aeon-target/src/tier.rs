//! Per-board tier source and caps. A board never gets T0 it did not earn: inherited or absent evidence is capped.

use aeon_confidence::{Confidence, Gate, Tier};

use crate::TargetError;
use crate::board::Evidence;
use crate::known::Known;

/// Where a board's instruction tiers come from, and the best tier it may claim.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TierSource {
    /// Own traces, inherited, or none.
    pub mode: Evidence,
    /// The board the tiers are borrowed from.
    pub inherit_from: Option<String>,
    /// The best tier this board may claim (`T0` only with own evidence).
    pub max_tier: Tier,
    /// The board key to read in the confidence file.
    pub tier_board: String,
    /// Repository path of the confidence file.
    pub core_file: Known<String>,
}

/// The cap rule. Own evidence is uncapped. Inherited evidence from the same SoC is capped at T1. Different SoC or no
/// evidence is capped at the SoC's cross-SoC cap, and never better than T1.
pub(crate) fn cap(mode: Evidence, same_soc_parent: bool, soc_cap: Tier) -> Tier {
    match mode {
        Evidence::Own => Tier::T0,
        Evidence::Inherited if same_soc_parent => Tier::T1,
        Evidence::Inherited | Evidence::None => soc_cap.max(Tier::T1),
    }
}

impl TierSource {
    /// The effective tier of a mnemonic on this board: the confidence file's tier (this board's section, or the board
    /// it inherits from) made no better than the cap. `None` evidence reads no board section, so a form executed on
    /// another board's stock never counts here.
    #[must_use]
    pub fn tier_of(&self, conf: &Confidence, mnemonic: &str) -> Tier {
        let raw = conf.tier_of(mnemonic, Some(&self.tier_board));
        raw.max(self.max_tier)
    }

    /// The vendor assembler option a form needs (`-mm`, ...), from the same data file.
    #[must_use]
    pub fn option_gate<'a>(&self, conf: &'a Confidence, mnemonic: &str) -> Option<&'a str> {
        conf.gate_option_of(mnemonic)
    }

    /// The full gate of a mnemonic.
    #[must_use]
    pub fn gate(&self, conf: &Confidence, mnemonic: &str) -> Gate {
        conf.gate_of(mnemonic)
    }

    /// Own evidence must have rows: some form must carry this board's section.
    ///
    /// # Errors
    /// `own` evidence without any `boards.<section>` row in the file.
    pub fn check_own_evidence(&self, conf: &Confidence) -> Result<(), TargetError> {
        if self.mode == Evidence::Own && !conf.forms().any(|f| f.boards.contains_key(&self.tier_board)) {
            return Err(TargetError(format!(
                "evidence is own but the confidence file has no rows for `{}`",
                self.tier_board
            )));
        }
        Ok(())
    }
}
