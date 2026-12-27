//! The board overlay layer (`aeon.target.board/1`): memory map, link, ABI id, stock link, compiler evidence,
//! inheritance and confidence evidence. Facts that live in the emulator board profile are read through it.

use serde_json::Value;

use crate::TargetError;
use crate::json::{self, Obj, fail, object, only_keys};
use crate::known::{Known, Status, Tag};
use crate::mmio::{self, MmioWindow};

/// A named address range. Base or size may be unknown.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Region {
    /// Region id.
    pub id: String,
    /// Kind: `flash`, `flash-xip`, `ram`, `ram-alias`, `mmio`, `slot`, `stack` or `other`.
    pub kind: String,
    /// Base address.
    pub base: Known<u64>,
    /// Size in bytes.
    pub size: Known<u64>,
    /// Evidence tag.
    pub tag: Tag,
}

/// Linker input facts.
#[derive(Clone, Debug, PartialEq, Eq, Default)]
pub struct Link {
    /// Measured, inferred or unknown.
    pub status: Status,
    /// Linker-script generator template id.
    pub template: Known<String>,
    /// Region id a module is linked at.
    pub load_region: Known<String>,
    /// Symbol prefix.
    pub symbol_prefix: Known<String>,
    /// Relocation types the flat-blob path accepts.
    pub relocation_whitelist: Known<Vec<String>>,
}

/// Where per-instruction tiers come from for a board.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Evidence {
    /// The board's own firmware traces.
    Own,
    /// Borrowed from another board; flagged and capped.
    Inherited,
    /// Nothing known.
    None,
}

/// The `confidence` block.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ConfidenceRef {
    /// Own, inherited or none.
    pub evidence: Evidence,
    /// The board tiers are borrowed from.
    pub inherit_from: Option<String>,
    /// Key under `boards` in the confidence file (defaults to the board id).
    pub section: String,
}

/// Groups copied from another overlay, visibly flagged.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Inherits {
    /// The overlay the groups come from.
    pub board: String,
    /// The group names.
    pub groups: Vec<String>,
}

/// A parsed board overlay (after inheritance was applied by the caller).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Board {
    /// Board id, equal to the file name.
    pub id: String,
    /// Repository path of the `emu.board/1` profile.
    pub profile: String,
    /// Core id.
    pub core: String,
    /// SoC id.
    pub soc: String,
    /// ABI variant id.
    pub abi: Known<String>,
    /// Instructions the compiler may use without an extra option: `common` or a board id. An admission rule, not a tier.
    pub instructions: Known<String>,
    /// Board id to give a compiler that does not know this board.
    pub compile_as: Known<String>,
    /// Rounding of the float runtime: `stock` (when absent) or `ieee`.
    pub soft_float: Known<String>,
    /// Memory map status.
    pub memory_map_status: Status,
    /// Memory map regions, still holding their `*_from_profile` paths.
    pub regions: Vec<RawRegion>,
    /// Linker input facts.
    pub link: Link,
    /// Compiler name (`compiler_evidence.compiler`).
    pub compiler: Known<String>,
    /// Compiler flags (`compiler_evidence.flags`).
    pub compiler_flags: Known<Vec<String>>,
    /// Stock symbol count.
    pub stock_symbols: Known<u64>,
    /// Inheritance, if any.
    pub inherits: Option<Inherits>,
    /// Confidence evidence.
    pub confidence: ConfidenceRef,
    /// MMIO windows of the board.
    pub mmio_windows: Vec<MmioWindow>,
}

/// A region before profile paths are resolved.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RawRegion {
    /// The region with literal values.
    pub region: Region,
    /// Dotted profile path supplying the base.
    pub base_from: Option<String>,
    /// Dotted profile path supplying the size.
    pub size_from: Option<String>,
    /// Dotted profile path supplying the first address after the region; the missing one of base and size follows.
    pub end_from: Option<String>,
}

/// Groups a board may inherit.
pub(crate) const GROUPS: &[&str] = &["memory_map", "link", "abi", "stock_link", "compiler_evidence"];
const KEYS: &[&str] = &[
    "schema",
    "id",
    "profile",
    "core",
    "soc",
    "inherits",
    "abi",
    "instructions",
    "compile_as",
    "soft_float",
    "memory_map",
    "link",
    "stock_link",
    "compiler_evidence",
    "confidence",
    "mmio_windows",
    "notes",
];

fn region(value: &Value, what: &str) -> Result<RawRegion, TargetError> {
    let obj = object(value, what)?;
    only_keys(
        obj,
        &[
            "id",
            "kind",
            "base",
            "size",
            "size_from_profile",
            "base_from_profile",
            "end_from_profile",
            "tag",
            "evidence",
        ],
        what,
    )?;
    let kind = obj.get("kind").and_then(Value::as_str).unwrap_or("other").to_owned();
    if !["flash", "flash-xip", "ram", "ram-alias", "mmio", "slot", "stack", "other"].contains(&kind.as_str()) {
        return fail(format!("{what}: bad region kind `{kind}`"));
    }
    let from = |k: &str| json::opt_str(obj, k, what).map(|v| v.known().cloned());
    Ok(RawRegion {
        region: Region {
            id: json::req_id(obj, "id", what)?,
            kind,
            base: json::opt_addr(obj, "base", what)?,
            size: json::opt_addr(obj, "size", what)?,
            tag: json::tag(obj, what)?,
        },
        base_from: from("base_from_profile")?,
        size_from: from("size_from_profile")?,
        end_from: from("end_from_profile")?,
    })
}

fn group<'a>(obj: &'a Obj, key: &str, allowed: &[&str], what: &str) -> Result<Option<&'a Obj>, TargetError> {
    let Some(v) = obj.get(key) else { return Ok(None) };
    let o = object(v, what)?;
    only_keys(o, allowed, what)?;
    Ok(Some(o))
}

fn link(obj: &Obj, what: &str) -> Result<Link, TargetError> {
    let allowed = [
        "status",
        "template",
        "load_region",
        "entry_symbol",
        "stock_symbol_include",
        "symbol_prefix",
        "relocation_whitelist",
        "notes",
    ];
    let Some(l) = group(obj, "link", &allowed, what)? else { return Ok(Link::default()) };
    Ok(Link {
        status: json::status(l, what)?,
        template: json::opt_str(l, "template", what)?,
        load_region: json::opt_str(l, "load_region", what)?,
        symbol_prefix: json::opt_str(l, "symbol_prefix", what)?,
        relocation_whitelist: json::str_list(l, "relocation_whitelist", what)?,
    })
}

fn confidence(obj: &Obj, id: &str, what: &str) -> Result<ConfidenceRef, TargetError> {
    let Some(c) = group(obj, "confidence", &["evidence", "inherit_from", "section", "notes"], what)? else {
        return Ok(ConfidenceRef { evidence: Evidence::None, inherit_from: None, section: id.to_owned() });
    };
    let evidence = match json::req_str(c, "evidence", what)?.as_str() {
        "own" => Evidence::Own,
        "inherited" => Evidence::Inherited,
        "none" => Evidence::None,
        other => return fail(format!("{what}: bad confidence evidence `{other}`")),
    };
    let inherit_from = json::opt_str(c, "inherit_from", what)?.known().cloned();
    if let Some(from) = &inherit_from
        && !json::valid_id(from)
    {
        return fail(format!("{what}: bad inherit_from `{from}`"));
    }
    let section = json::opt_str(c, "section", what)?.known().cloned().unwrap_or_else(|| id.to_owned());
    Ok(ConfidenceRef { evidence, inherit_from, section })
}

/// The shape check of a raw overlay (used for the overlay and, before merging, for its parent).
pub(crate) fn check_inherits(obj: &Obj, what: &str) -> Result<Option<Inherits>, TargetError> {
    let Some(i) = group(obj, "inherits", &["board", "groups", "state", "reason"], what)? else { return Ok(None) };
    if i.get("state").and_then(Value::as_str) != Some("inherited-unverified") {
        return fail(format!("{what}: inherits.state must be `inherited-unverified`"));
    }
    let groups = json::str_list(i, "groups", what)?.require("inherits.groups")?.clone();
    if let Some(bad) = groups.iter().find(|g| !GROUPS.contains(&g.as_str())) {
        return fail(format!("{what}: cannot inherit group `{bad}`"));
    }
    Ok(Some(Inherits { board: json::req_id(i, "board", what)?, groups }))
}

/// Parse a board overlay whose inherited groups were already merged in. `file_id` is the file name without `.json`.
pub(crate) fn parse(value: &Value, file_id: &str) -> Result<Board, TargetError> {
    let what = format!("board `{file_id}`");
    let obj = object(value, &what)?;
    only_keys(obj, KEYS, &what)?;
    if json::req_str(obj, "schema", &what)? != "aeon.target.board/1" {
        return fail(format!("{what}: wrong schema"));
    }
    let id = json::req_id(obj, "id", &what)?;
    if id != file_id {
        return fail(format!("{what}: id `{id}` does not match the file name"));
    }
    let mm = group(obj, "memory_map", &["status", "regions", "notes"], &what)?;
    let (memory_map_status, regions) = match mm {
        None => (Status::Unknown, Vec::new()),
        Some(m) => {
            let items = m.get("regions").and_then(Value::as_array).map_or(&[][..], Vec::as_slice);
            (json::status(m, &what)?, items.iter().map(|r| region(r, &what)).collect::<Result<_, _>>()?)
        }
    };
    let ce = group(obj, "compiler_evidence", &["status", "compiler", "flags", "tag", "evidence"], &what)?;
    let sl = group(obj, "stock_link", &["status", "reference", "symbols", "prototypes", "image_family"], &what)?;
    let (compiler, compiler_flags) = match ce {
        Some(c) => (json::opt_str(c, "compiler", &what)?, json::str_list(c, "flags", &what)?),
        None => (Known::Unknown, Known::Unknown),
    };
    Ok(Board {
        confidence: confidence(obj, &id, &what)?,
        mmio_windows: mmio::parse(obj, &format!("board {id}"))?,
        id,
        profile: json::req_str(obj, "profile", &what)?,
        core: json::req_id(obj, "core", &what)?,
        soc: json::req_id(obj, "soc", &what)?,
        abi: json::opt_str(obj, "abi", &what)?,
        instructions: json::opt_str(obj, "instructions", &what)?,
        compile_as: json::opt_str(obj, "compile_as", &what)?,
        soft_float: json::opt_str(obj, "soft_float", &what)?,
        memory_map_status,
        regions,
        link: link(obj, &what)?,
        compiler,
        compiler_flags,
        stock_symbols: sl.map_or(Ok(Known::Unknown), |s| json::opt_count(s, "symbols", &what))?,
        inherits: check_inherits(obj, &what)?,
    })
}
