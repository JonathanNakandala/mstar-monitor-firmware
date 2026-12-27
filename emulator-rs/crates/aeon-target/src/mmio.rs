//! MMIO windows (`mmio_windows` of a SoC or board layer): address ranges that are device registers, each with an
//! evidence tag. A size that is not known stays unknown; `upper_bound` is a safety limit for scanners, not a size.

use serde_json::Value;

use crate::TargetError;
use crate::json::{self, Obj, fail, object, only_keys};
use crate::known::{Known, Tag};

/// One window.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct MmioWindow {
    /// Window id.
    pub id: String,
    /// `register-space`, `device` or `documented-registers`.
    pub kind: String,
    /// First address.
    pub base: u64,
    /// Size in bytes, when known.
    pub size: Known<u64>,
    /// Exclusive scan limit for a window of unknown size.
    pub upper_bound: Option<u64>,
    /// Evidence tag.
    pub tag: Tag,
    /// Where the layer came from (`soc mst9u4` or `board dell-up2718q`).
    pub origin: String,
}

impl MmioWindow {
    /// The exclusive end used to decide whether an address is inside: base + size, else the upper bound, else the one
    /// byte at the base (an unknown extent never grows by a guess).
    #[must_use]
    pub fn scan_end(&self) -> u64 {
        match (&self.size, self.upper_bound) {
            (Known::Known(n), _) => self.base.saturating_add(*n),
            (Known::Unknown, Some(end)) => end,
            (Known::Unknown, None) => self.base.saturating_add(1),
        }
    }

    /// True when `addr` lies in the window by [`MmioWindow::scan_end`].
    #[must_use]
    pub fn contains(&self, addr: u64) -> bool {
        addr >= self.base && addr < self.scan_end()
    }
}

fn window(value: &Value, origin: &str) -> Result<MmioWindow, TargetError> {
    let what = format!("{origin} mmio window");
    let o: &Obj = object(value, &what)?;
    only_keys(o, &["id", "kind", "base", "size", "upper_bound", "tag", "evidence"], &what)?;
    let base = json::opt_addr(o, "base", &what)?.require("window base").cloned()?;
    let upper_bound = json::opt_addr(o, "upper_bound", &what)?.known().copied();
    let size = json::opt_addr(o, "size", &what)?;
    if let Some(end) = upper_bound
        && end <= base
    {
        return fail(format!("{what}: upper_bound is not above base"));
    }
    if json::req_str(o, "evidence", &what)?.is_empty() {
        return fail(format!("{what}: empty evidence"));
    }
    Ok(MmioWindow {
        id: json::req_id(o, "id", &what)?,
        kind: o.get("kind").and_then(Value::as_str).unwrap_or("device").to_owned(),
        base,
        size,
        upper_bound,
        tag: json::tag(o, &what)?,
        origin: origin.to_owned(),
    })
}

/// Parse the `mmio_windows` list of a layer object (absent: none).
pub(crate) fn parse(layer: &Obj, origin: &str) -> Result<Vec<MmioWindow>, TargetError> {
    match layer.get("mmio_windows") {
        None | Some(Value::Null) => Ok(Vec::new()),
        Some(Value::Array(items)) => items.iter().map(|v| window(v, origin)).collect(),
        Some(_) => fail(format!("{origin}: mmio_windows is not a list")),
    }
}
