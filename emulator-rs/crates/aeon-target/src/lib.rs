//! Toolchain `Target` loader: reads the core, SoC and board overlay files under
//! `compiler/targets/` and the `emu.board/1` profile an overlay points at, and returns one [`Target`] per
//! board. Unknown is data ([`Known::Unknown`]), never a default. A board whose tiers are inherited or absent is
//! capped at T1 ([`TierSource`]); only a board with its own traces may claim T0.
//!
//! The loader reads files at run time from a repository root, so a new board is a data change. Unknown keys and
//! malformed values are errors, as in `schema/aeon_target.schema.json`.
#![forbid(unsafe_code)]
// "SoC" is a word here, not an identifier.
#![allow(clippy::doc_markdown)]

mod board;
mod core;
mod json;
mod known;
mod mmio;
mod profile;
mod soc;
mod spr;
mod target;
mod tier;

use std::fmt;

pub use board::{Board, ConfidenceRef, Evidence, Inherits, Link, RawRegion, Region};
pub use core::{Abi, Codegen, Core, FeatureDef};
pub use known::{Known, Status, Tag};
pub use mmio::MmioWindow;
pub use soc::{FeatureFact, FeatureState, Soc};
pub use spr::{Effect, SprEntry};
pub use target::{Feature, Target, TargetSet};
pub use tier::TierSource;

/// A malformed, inconsistent or missing layer file.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TargetError(pub String);

impl fmt::Display for TargetError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "target: {}", self.0)
    }
}

impl std::error::Error for TargetError {}
