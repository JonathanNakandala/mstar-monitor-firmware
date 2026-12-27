//! The `--allow-unconfirmed` policy: which tiers a tool may emit, and what a refusal says.

use std::fmt;

use crate::{Ban, Tier};

/// The `--allow-unconfirmed=` value. Absent means [`Limit::Confirmed`] (T0 only).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Limit {
    /// No flag: T0 only.
    Confirmed,
    /// `=T1`: T1 and better.
    T1,
    /// `=T2`: T2 and better.
    T2,
    /// `=T3`: decode-only forms too (assembler only).
    T3,
}

impl Limit {
    /// Parse the flag value for the assembler: `T1`, `T2` or `T3`.
    ///
    /// # Errors
    /// Any other value (T0 is the default, T4 is never allowed).
    pub fn parse(value: &str) -> Result<Self, String> {
        match value {
            "T1" => Ok(Self::T1),
            "T2" => Ok(Self::T2),
            "T3" => Ok(Self::T3),
            other => {
                Err(format!("`{other}` is not a valid --allow-unconfirmed value (T1, T2 or T3; T4 is never allowed)"))
            }
        }
    }

    /// Parse the compiler's `-munconfirmed-insns=` value: as [`Limit::parse`], but T3 is an error.
    ///
    /// # Errors
    /// An invalid value, or `T3` ("compiler cannot emit decode-only forms").
    pub fn parse_for_compiler(value: &str) -> Result<Self, String> {
        match Self::parse(value)? {
            Self::T3 => Err("compiler cannot emit decode-only forms".to_owned()),
            limit => Ok(limit),
        }
    }

    /// The worst tier this limit admits.
    #[must_use]
    pub const fn worst_tier(self) -> Tier {
        match self {
            Self::Confirmed => Tier::T0,
            Self::T1 => Tier::T1,
            Self::T2 => Tier::T2,
            Self::T3 => Tier::T3,
        }
    }

    /// The flag value that would admit a tier (`None` for T0, which needs none, and T4, never).
    #[must_use]
    pub const fn admitting(tier: Tier) -> Option<Self> {
        match tier {
            Tier::T0 | Tier::T4 => None,
            Tier::T1 => Some(Self::T1),
            Tier::T2 => Some(Self::T2),
            Tier::T3 => Some(Self::T3),
        }
    }
}

/// What a tool admits. `allow_banned` is the assembler's `--allow-banned=<mnemonic>` (hand-written assembly).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Policy {
    /// The tier limit.
    pub limit: Limit,
    /// Banned mnemonics admitted anyway (the caller prints a warning).
    pub allow_banned: Vec<String>,
}

impl Default for Policy {
    fn default() -> Self {
        Self { limit: Limit::Confirmed, allow_banned: Vec::new() }
    }
}

/// A refused instruction: always a hard error, never a warning.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Refusal {
    /// The mnemonic.
    pub mnemonic: String,
    /// Its tier on the board.
    pub tier: Tier,
    /// Its ban, when banned.
    pub ban: Option<Ban>,
    /// The `--allow-unconfirmed` value that would admit it (`None`: no value does).
    pub admitted_by: Option<Limit>,
}

impl fmt::Display for Refusal {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "refused `{}`: tier {}", self.mnemonic, self.tier)?;
        if let Some(ban) = &self.ban {
            write!(
                f,
                ", banned ({}; evidence {}); only --allow-banned={} admits it",
                ban.reason, ban.reference, self.mnemonic
            )?;
            return Ok(());
        }
        match self.admitted_by {
            Some(Limit::T1) => write!(f, "; --allow-unconfirmed=T1 would admit it"),
            Some(Limit::T2) => write!(f, "; --allow-unconfirmed=T2 would admit it"),
            Some(Limit::T3) => write!(f, "; --allow-unconfirmed=T3 would admit it"),
            _ => write!(f, "; no --allow-unconfirmed value admits a form of this tier"),
        }
    }
}

impl std::error::Error for Refusal {}

impl Policy {
    pub(crate) fn check(&self, mnemonic: &str, tier: Tier, ban: Option<&Ban>) -> Result<(), Refusal> {
        let banned = ban.is_some() && !self.allow_banned.iter().any(|m| m == mnemonic);
        let in_limit = tier != Tier::T4 && tier <= self.limit.worst_tier();
        if in_limit && !banned {
            return Ok(());
        }
        Err(Refusal { mnemonic: mnemonic.to_owned(), tier, ban: ban.cloned(), admitted_by: Limit::admitting(tier) })
    }
}
