//! The SoC layer (`aeon.target.soc/1`): which core, per-feature evidence, tier-inheritance cap.

use std::collections::BTreeMap;

use aeon_confidence::Tier;
use serde_json::Value;

use crate::TargetError;
use crate::json::{self, fail, object, only_keys};
use crate::known::Tag;
use crate::mmio::{self, MmioWindow};

/// Whether a SoC has a core feature. No evidence is `Unknown`, never `Absent`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FeatureState {
    /// Evidence says present.
    Present,
    /// Evidence says absent.
    Absent,
    /// No evidence either way.
    Unknown,
}

/// One feature's state on a SoC.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FeatureFact {
    /// Present, absent or unknown.
    pub state: FeatureState,
    /// Evidence tag.
    pub tag: Tag,
    /// Evidence text (own words).
    pub evidence: String,
}

/// A silicon family.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Soc {
    /// SoC id, equal to the file name.
    pub id: String,
    /// The core it carries.
    pub core: String,
    /// Feature facts by core feature name.
    pub features: BTreeMap<String, FeatureFact>,
    /// The best tier a board of another SoC may inherit.
    pub cross_soc_max_tier: Tier,
    /// MMIO windows of the SoC.
    pub mmio_windows: Vec<MmioWindow>,
}

const KEYS: &[&str] = &[
    "schema",
    "id",
    "name",
    "core",
    "core_tag",
    "core_version_register",
    "features",
    "cache",
    "mmu",
    "peripheral_map",
    "interrupt_controller",
    "dma_engines",
    "mmio_windows",
    "tier_inheritance",
    "notes",
];

/// Parse a SoC file. `file_id` is the file name without `.json`.
pub(crate) fn parse(value: &Value, file_id: &str) -> Result<Soc, TargetError> {
    let what = format!("soc `{file_id}`");
    let obj = object(value, &what)?;
    only_keys(obj, KEYS, &what)?;
    if json::req_str(obj, "schema", &what)? != "aeon.target.soc/1" {
        return fail(format!("{what}: wrong schema"));
    }
    let id = json::req_id(obj, "id", &what)?;
    if id != file_id {
        return fail(format!("{what}: id `{id}` does not match the file name"));
    }
    let mut features = BTreeMap::new();
    let feats = obj.get("features").ok_or_else(|| TargetError(format!("{what}: missing features")))?;
    for (name, f) in object(feats, &what)? {
        let fo = object(f, &what)?;
        only_keys(fo, &["state", "tag", "evidence"], &what)?;
        let state = match json::req_str(fo, "state", &what)?.as_str() {
            "present" => FeatureState::Present,
            "absent" => FeatureState::Absent,
            "unknown" => FeatureState::Unknown,
            other => return fail(format!("{what}: feature `{name}` has bad state `{other}`")),
        };
        let evidence = json::opt_str(fo, "evidence", &what)?.known().cloned().unwrap_or_default();
        let tag = json::tag(fo, &what)?;
        if state == FeatureState::Absent && evidence.is_empty() {
            return fail(format!("{what}: feature `{name}` is absent without evidence (no evidence means unknown)"));
        }
        features.insert(name.clone(), FeatureFact { state, tag, evidence });
    }
    // Missing means T1: a board never inherits T0 silently.
    let mut cross_soc_max_tier = Tier::T1;
    if let Some(ti) = obj.get("tier_inheritance") {
        let ti = object(ti, &what)?;
        only_keys(ti, &["cross_soc_max_tier", "family_ids", "note"], &what)?;
        let cap = json::req_str(ti, "cross_soc_max_tier", &what)?;
        cross_soc_max_tier = Tier::parse(&cap).ok_or_else(|| TargetError(format!("{what}: bad tier `{cap}`")))?;
    }
    let mmio_windows = mmio::parse(obj, &format!("soc {id}"))?;
    Ok(Soc { id, core: json::req_id(obj, "core", &what)?, features, cross_soc_max_tier, mmio_windows })
}
