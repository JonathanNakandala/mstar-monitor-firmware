//! `TargetSet` (a repository root) and `Target` (one resolved board): core, SoC, board, ABI, features, memory map and
//! tier source. The board is always named by the caller; nothing here defaults to a board.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use aeon_confidence::Confidence;
use serde_json::Value;

use crate::TargetError;
use crate::board::{self, Board, Evidence, RawRegion, Region};
use crate::core::{self, Abi, Core, FeatureDef};
use crate::json::fail;
use crate::known::{Known, Status, Tag};
use crate::mmio::MmioWindow;
use crate::profile::{self, Profile};
use crate::soc::{self, FeatureState, Soc};
use crate::tier::{self, TierSource};

/// Directory of the layer files below the repository root.
const TARGETS_DIR: &str = "compiler/targets";

/// A core feature on this target: the core's definition plus what the SoC's evidence says.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Feature {
    /// The core's definition.
    pub def: FeatureDef,
    /// Present, absent or unknown on this SoC.
    pub state: FeatureState,
    /// Evidence tag.
    pub tag: Tag,
}

/// One resolved board.
#[derive(Clone, Debug)]
pub struct Target {
    /// The core.
    pub core: Core,
    /// The SoC.
    pub soc: Soc,
    /// The board overlay, inherited groups merged in.
    pub board: Board,
    /// The selected ABI variant.
    pub abi: Known<Abi>,
    /// Core features with this SoC's state.
    pub features: BTreeMap<String, Feature>,
    /// Memory map; unknown when the overlay has none.
    pub memory_map: Known<Vec<Region>>,
    /// Where tiers come from and the cap.
    pub tier_source: TierSource,
    /// Groups taken from another overlay, with the overlay name (unverified).
    pub inherited: BTreeMap<String, String>,
    /// SHA-256 of the profile file (build manifests record it with the board id).
    pub profile_sha256: String,
    /// Flash size read through the profile.
    pub flash_size: Known<u64>,
    root: PathBuf,
}

/// The layer files under a repository root.
#[derive(Clone, Debug)]
pub struct TargetSet {
    root: PathBuf,
}

fn read_layer(root: &Path, dir: &str, id: &str) -> Result<Value, TargetError> {
    if !crate::json::valid_id(id) {
        return fail(format!("`{id}` is not a valid id"));
    }
    let path = root.join(TARGETS_DIR).join(dir).join(format!("{id}.json"));
    let text = fs::read_to_string(&path).map_err(|e| TargetError(format!("{}: {e}", path.display())))?;
    serde_json::from_str(&text).map_err(|e| TargetError(format!("{}: {e}", path.display())))
}

impl TargetSet {
    /// Open the layer files below `root` (the repository root; profile paths are relative to it).
    #[must_use]
    pub fn open(root: impl Into<PathBuf>) -> Self {
        Self { root: root.into() }
    }

    /// Board overlay ids, sorted.
    ///
    /// # Errors
    /// The boards directory cannot be read.
    pub fn board_ids(&self) -> Result<Vec<String>, TargetError> {
        let dir = self.root.join(TARGETS_DIR).join("boards");
        let mut ids: Vec<String> = fs::read_dir(&dir)
            .map_err(|e| TargetError(format!("{}: {e}", dir.display())))?
            .filter_map(|e| e.ok()?.file_name().to_str()?.strip_suffix(".json").map(str::to_owned))
            .collect();
        ids.sort();
        Ok(ids)
    }

    fn board_overlay(&self, id: &str) -> Result<(Value, Board), TargetError> {
        let raw = read_layer(&self.root, "boards", id)?;
        let parsed = board::parse(&raw, id)?;
        Ok((raw, parsed))
    }

    /// Resolve a board. `core_id`, when given, must equal the board's core (the `--target` check).
    ///
    /// # Errors
    /// Any malformed or inconsistent layer file, or a missing file.
    pub fn resolve(&self, board_id: &str, core_id: Option<&str>) -> Result<Target, TargetError> {
        let (mut raw, own) = self.board_overlay(board_id)?;
        if let Some(want) = core_id
            && want != own.core
        {
            return fail(format!("--target `{want}` does not match board `{board_id}` (core `{}`)", own.core));
        }
        let mut inherited = BTreeMap::new();
        if let Some(inh) = &own.inherits {
            let (parent_raw, parent) = self.board_overlay(&inh.board)?;
            if parent.core != own.core {
                return fail(format!("{board_id}: cannot inherit from `{}` (different core)", inh.board));
            }
            let (Some(target), Some(source)) = (raw.as_object_mut(), parent_raw.as_object()) else {
                return fail(format!("{board_id}: overlay is not an object"));
            };
            for group in &inh.groups {
                if target.contains_key(group) {
                    return fail(format!("{board_id}: group `{group}` is both inherited and defined"));
                }
                if let Some(v) = source.get(group) {
                    target.insert(group.clone(), v.clone());
                    inherited.insert(group.clone(), inh.board.clone());
                }
            }
        }
        let board = board::parse(&raw, board_id)?;
        self.assemble(board, inherited)
    }

    fn assemble(&self, board: Board, inherited: BTreeMap<String, String>) -> Result<Target, TargetError> {
        let id = &board.id;
        let core = core::parse(&read_layer(&self.root, "cores", &board.core)?, &board.core)?;
        let soc = soc::parse(&read_layer(&self.root, "socs", &board.soc)?, &board.soc)?;
        if soc.core != core.id {
            return fail(format!("soc `{}` is built on core `{}`, board `{id}` wants `{}`", soc.id, soc.core, core.id));
        }
        let profile = profile::load(&self.root.join(&board.profile))?;
        if profile.text("id") != Some(id.as_str()) {
            return fail(format!("{}: profile id is not `{id}`", board.profile));
        }
        if profile.text("soc").map(str::to_lowercase).as_deref() != Some(soc.id.as_str()) {
            return fail(format!("{}: profile soc is not `{}`", board.profile, soc.id));
        }
        let abi = match &board.abi {
            Known::Unknown => Known::Unknown,
            Known::Known(a) => core
                .abi_variants
                .get(a)
                .cloned()
                .map(Known::Known)
                .ok_or_else(|| TargetError(format!("{id}: unknown abi variant `{a}` for core `{}`", core.id)))?,
        };
        let features = core
            .features
            .iter()
            .map(|(name, def)| {
                let fact = soc.features.get(name);
                let state = fact.map_or(FeatureState::Unknown, |f| f.state);
                (name.clone(), Feature { def: def.clone(), state, tag: fact.map_or(Tag::U, |f| f.tag) })
            })
            .collect();
        let tier_source = self.tier_source(&board, &core, &soc)?;
        let memory_map = memory_map(&board, &profile)?;
        let flash_size = profile.addr_at("flash.size").map_or(Known::Unknown, Known::Known);
        Ok(Target {
            abi,
            features,
            memory_map,
            tier_source,
            inherited,
            profile_sha256: profile.sha256,
            flash_size,
            core,
            soc,
            board,
            root: self.root.clone(),
        })
    }

    fn tier_source(&self, board: &Board, core: &Core, soc: &Soc) -> Result<TierSource, TargetError> {
        let c = &board.confidence;
        let mut same_soc = false;
        if c.evidence == Evidence::Inherited {
            let Some(from) = &c.inherit_from else {
                return fail(format!("{}: confidence is inherited but inherit_from is missing", board.id));
            };
            same_soc = self.board_overlay(from)?.1.soc == board.soc;
        }
        let tier_board = match (&c.evidence, &c.inherit_from) {
            (Evidence::Inherited, Some(from)) => from.clone(),
            _ => c.section.clone(),
        };
        Ok(TierSource {
            mode: c.evidence,
            inherit_from: c.inherit_from.clone(),
            max_tier: tier::cap(c.evidence, same_soc, soc.cross_soc_max_tier),
            tier_board,
            core_file: core.confidence_file.clone(),
        })
    }
}

fn memory_map(board: &Board, profile: &Profile) -> Result<Known<Vec<Region>>, TargetError> {
    if board.memory_map_status == Status::Unknown {
        return Ok(Known::Unknown);
    }
    board.regions.iter().map(|r| resolve_region(r, profile)).collect::<Result<_, _>>().map(Known::Known)
}

fn resolve_region(r: &RawRegion, profile: &Profile) -> Result<Region, TargetError> {
    let at = |path: &str| profile.addr_at(path).map_or(Known::Unknown, Known::Known);
    let mut region = r.region.clone();
    if let Some(path) = &r.base_from {
        region.base = at(path);
    }
    if let Some(path) = &r.size_from {
        region.size = at(path);
    }
    let Some(path) = &r.end_from else { return Ok(region) };
    let below = |given: u64| match at(path) {
        Known::Known(end) => end.checked_sub(given).map_or_else(
            || fail(format!("region `{}`: ends below its start", region.id)),
            |left| Ok(Known::Known(left)),
        ),
        Known::Unknown => Ok(Known::Unknown),
    };
    match (&region.base, &region.size) {
        (Known::Known(base), Known::Unknown) => region.size = below(*base)?,
        (Known::Unknown, Known::Known(size)) => region.base = below(*size)?,
        _ => return fail(format!("region `{}`: end_from_profile needs base or size, and not both", region.id)),
    }
    Ok(region)
}

impl Target {
    /// A region by id.
    ///
    /// # Errors
    /// The memory map is unknown, or has no such region.
    pub fn region(&self, id: &str) -> Result<&Region, TargetError> {
        let map = self.memory_map.require(&format!("{}: memory map", self.board.id))?;
        map.iter().find(|r| r.id == id).ok_or_else(|| TargetError(format!("{}: no region `{id}`", self.board.id)))
    }

    /// Every MMIO window of the SoC and the board, SoC first.
    #[must_use]
    pub fn mmio_windows(&self) -> Vec<MmioWindow> {
        self.soc.mmio_windows.iter().chain(&self.board.mmio_windows).cloned().collect()
    }

    /// Load this core's confidence file (the path the core layer names).
    ///
    /// # Errors
    /// No confidence file named, unreadable, malformed, or own evidence without rows for this board.
    pub fn confidence(&self) -> Result<Confidence, TargetError> {
        let rel = self.tier_source.core_file.require("confidence_file")?;
        let path = self.root.join(rel);
        let text = fs::read_to_string(&path).map_err(|e| TargetError(format!("{}: {e}", path.display())))?;
        let conf = Confidence::from_json(&text).map_err(|e| TargetError(e.to_string()))?;
        self.tier_source.check_own_evidence(&conf)?;
        Ok(conf)
    }

    /// Lines a tool must print when anything on this target is inherited or capped.
    #[must_use]
    pub fn warnings(&self) -> Vec<String> {
        let id = &self.board.id;
        let mut out: Vec<String> =
            self.inherited.iter().map(|(g, b)| format!("{id}: {g} inherited from {b} (unverified)")).collect();
        if self.tier_source.mode != Evidence::Own {
            let from = self.tier_source.inherit_from.as_deref().map(|b| format!(" from {b}")).unwrap_or_default();
            out.push(format!(
                "{id}: instruction tiers {:?}{from}, capped at {} (never silently T0)",
                self.tier_source.mode, self.tier_source.max_tier
            ));
        }
        out
    }
}
