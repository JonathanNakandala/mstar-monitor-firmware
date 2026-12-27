//! The per-board source map, `emu.source-map/1` (sidecar `data/boards/<id>.source.json`): which ports a board has, what the
//! emulator can serve on each, and the board events that already exist for it. The board loader is not involved.

use crate::error::{Result, err};
use crate::json::{check_name, number_of, object, only_keys, string};
use serde_json::Value;
use std::collections::BTreeMap;

/// Schema name of a map.
pub const SOURCE_MAP_SCHEMA: &str = "emu.source-map/1";

/// Class of a port.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PortClass {
    /// `DisplayPort`.
    Dp,
    /// HDMI.
    Hdmi,
}

/// How far the board's receiver is understood.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Status {
    /// The receiver reads are located and a source takes effect.
    Located,
    /// Described: the registers are known but no source locks the firmware yet.
    Partial,
    /// The reads that decide lock are not located: cable and standby scenarios only, formats have no effect.
    Unlocated,
}

impl Status {
    /// The word used in files.
    #[must_use]
    pub const fn word(self) -> &'static str {
        match self {
            Self::Located => "located",
            Self::Partial => "partial",
            Self::Unlocated => "unlocated",
        }
    }
}

/// The board events that plug and unplug a source, and what the plug attaches.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SourceEvents {
    /// Event that attaches the source.
    pub plug: String,
    /// Event that removes it.
    pub unplug: String,
    /// The one timing the plug event attaches without rows (`cta:97`): the existing event attaches fixed rows. A port
    /// whose receiver rows are computed (`rows`) has none.
    pub fixed_timing: Option<String>,
    /// `dp_msa`: the crate computes the receiver rows for any DP timing; `hdmi`: the HDMI receiver rows. The plug event
    /// then carries them (`rows` of an `emu.events/1` entry).
    pub rows: Option<String>,
    /// `gcp_depth`: a run attaches only the general control packet colour depth byte; `all` (default): every row; `lock`: every row and the armed latch bits as level rows.
    pub attach: Option<String>,
    /// a plug the window posts itself (start-up, F1) carries the computed rows of the default preset instead of
    /// the plug event's fixed rows.
    pub direct_rows: bool,
}

/// One port of a board.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PortMap {
    /// Class.
    pub class: PortClass,
    /// The firmware's own name of the input, where the port name is not it.
    pub label: Option<String>,
    /// Receiver index.
    pub rx: u32,
    /// Capture engine base address.
    pub capture_base: Option<u32>,
    /// Understanding of the receiver.
    pub status: Status,
    /// Cable events: unplug, plug.
    pub cable: Option<[String; 2]>,
    /// Lock events: lost, regained.
    pub lock: Option<[String; 2]>,
    /// Source events.
    pub source: Option<SourceEvents>,
    /// Where the evidence is.
    pub reads: String,
}

/// A board's source map.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SourceMap {
    /// Board id.
    pub board: String,
    /// Ports by name.
    pub ports: BTreeMap<String, PortMap>,
}

fn events_pair(g: &serde_json::Map<String, Value>, p: &str) -> Result<[String; 2]> {
    let list = g
        .get("events")
        .and_then(Value::as_array)
        .ok_or_else(|| err(format!("{p}.events"), "expected two event names"))?;
    match list.iter().map(|e| e.as_str().map(str::to_owned)).collect::<Option<Vec<_>>>().as_deref() {
        Some([a, b]) => Ok([a.clone(), b.clone()]),
        _ => Err(err(format!("{p}.events"), "expected two event names")),
    }
}

fn pair(o: &serde_json::Map<String, Value>, key: &str, path: &str) -> Result<Option<[String; 2]>> {
    let Some(v) = o.get(key) else { return Ok(None) };
    let p = format!("{path}.{key}");
    let g = object(v, &p)?;
    only_keys(g, &p, &["events"])?;
    events_pair(g, &p).map(Some)
}

fn source_events(s: &Value, p: &str) -> Result<SourceEvents> {
    let so = object(s, p)?;
    only_keys(so, p, &["events", "fixed_timing", "rows", "attach", "direct_rows"])?;
    let [plug, unplug] = events_pair(so, p)?;
    let text = |k: &str| so.get(k).and_then(Value::as_str).map(str::to_owned);
    let fixed_timing = text("fixed_timing");
    if let Some(f) = &fixed_timing {
        crate::Timing::named(f, &format!("{p}.fixed_timing"))?;
    }
    let (rows, attach) = (text("rows"), text("attach"));
    if let Some(r) = rows.as_deref().filter(|r| !matches!(*r, "dp_msa" | "hdmi")) {
        return Err(err(format!("{p}.rows"), format!("{r:?} is not dp_msa or hdmi")));
    }
    if let Some(a) = attach.as_deref().filter(|a| !matches!(*a, "gcp_depth" | "all" | "lock")) {
        return Err(err(format!("{p}.attach"), format!("{a:?} is not gcp_depth, all or lock")));
    }
    if fixed_timing.is_none() && rows.is_none() {
        return Err(err(p, "needs fixed_timing or rows"));
    }
    let direct_rows = so.get("direct_rows") == Some(&Value::Bool(true));
    if direct_rows && rows.is_none() {
        return Err(err(format!("{p}.direct_rows"), "needs rows"));
    }
    Ok(SourceEvents { plug, unplug, fixed_timing, rows, attach, direct_rows })
}

fn port(v: &Value, path: &str) -> Result<PortMap> {
    let o = object(v, path)?;
    only_keys(o, path, &["class", "label", "rx", "capture_base", "status", "cable", "lock", "source", "reads"])?;
    let class = match string(o, "class", path)? {
        "dp" => PortClass::Dp,
        "hdmi" => PortClass::Hdmi,
        c => return Err(err(format!("{path}.class"), format!("{c:?} is not dp or hdmi"))),
    };
    let status = match string(o, "status", path)? {
        "located" => Status::Located,
        "partial" => Status::Partial,
        "unlocated" => Status::Unlocated,
        s => return Err(err(format!("{path}.status"), format!("{s:?} is not located, partial or unlocated"))),
    };
    let rx = o.get("rx").and_then(number_of).and_then(|n| u32::try_from(n).ok());
    let capture_base = match o.get("capture_base") {
        None => None,
        Some(b) => Some(
            number_of(b)
                .and_then(|n| u32::try_from(n).ok())
                .ok_or_else(|| err(format!("{path}.capture_base"), "expected an address"))?,
        ),
    };
    let source = o.get("source").map(|s| source_events(s, &format!("{path}.source"))).transpose()?;
    Ok(PortMap {
        class,
        label: o.get("label").and_then(Value::as_str).map(str::to_owned),
        rx: rx.ok_or_else(|| err(format!("{path}.rx"), "expected a receiver index"))?,
        capture_base,
        status,
        cable: pair(o, "cable", path)?,
        lock: pair(o, "lock", path)?,
        source,
        reads: string(o, "reads", path)?.to_owned(),
    })
}

impl SourceMap {
    /// Parses a map. Unknown keys are errors (no register or content key of any kind exists in the schema).
    ///
    /// # Errors
    /// Bad JSON, wrong schema, unknown key, a bad value; the error names the path.
    pub fn parse(text: &str) -> Result<Self> {
        let v: Value = serde_json::from_str(text).map_err(|e| err("$", format!("not JSON: {e}")))?;
        let top = object(&v, "$")?;
        only_keys(top, "$", &["schema", "board", "ports"])?;
        if top.get("schema").and_then(Value::as_str) != Some(SOURCE_MAP_SCHEMA) {
            return Err(err("$.schema", format!("expected {SOURCE_MAP_SCHEMA:?}")));
        }
        let mut ports = BTreeMap::new();
        for (name, p) in object(top.get("ports").ok_or_else(|| err("$.ports", "required"))?, "$.ports")? {
            check_name(name, &format!("$.ports.{name}"))?;
            ports.insert(name.clone(), port(p, &format!("$.ports.{name}"))?);
        }
        Ok(Self { board: string(top, "board", "$")?.to_owned(), ports })
    }
}

const EMBEDDED: &[(&str, &str)] = &[
    ("dell-up2718q", include_str!("../../../data/boards/dell-up2718q.source.json")),
    ("ktc-m27p20p", include_str!("../../../data/boards/ktc-m27p20p.source.json")),
    ("cooler-master-gp27u", include_str!("../../../data/boards/cooler-master-gp27u.source.json")),
];

/// The board ids that have an embedded source map.
#[must_use]
pub fn embedded_map_ids() -> Vec<&'static str> {
    EMBEDDED.iter().map(|e| e.0).collect()
}

/// The embedded map of a board, parsed; `None` for a board without one.
///
/// # Errors
/// The embedded text is invalid (a test checks that it is not).
pub fn embedded_map(board: &str) -> Result<Option<SourceMap>> {
    EMBEDDED.iter().find(|e| e.0 == board).map(|e| SourceMap::parse(e.1)).transpose()
}
