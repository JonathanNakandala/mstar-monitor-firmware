//! Which socket serves which EDID. Only where a profile records how the firmware of one application chooses it
//! (`data/display-modes/ports.json`, keyed by the SHA-256 of the inflated application). Nothing is guessed.

// Indexing a `serde_json::Value` by name gives null when the name is absent; it cannot panic.
#![allow(clippy::indexing_slicing)]

use crate::bytes::{at, le32};
use anyhow::{Context, Result, bail};
use serde_json::Value;

/// The profiles that ship with the crate.
pub const PROFILES: &str = include_str!("../../../data/display-modes/ports.json");

/// One (socket, setting) that serves an EDID.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Assignment {
    /// Offset of the EDID in the application.
    pub edid_offset: usize,
    /// The socket, as far as it is known.
    pub port: String,
    /// The setting that selects this EDID.
    pub variant: String,
    /// The firmware's id of the slot or table.
    pub key: String,
    /// `confirmed` (read in code) or `inferred`.
    pub confidence: String,
}

fn num(v: &Value) -> Result<usize> {
    let s = v.as_str().context("number as hex text expected")?;
    Ok(usize::from_str_radix(s.trim_start_matches("0x"), 16)?)
}

fn text(v: &Value) -> String {
    v.as_str().unwrap_or_default().to_owned()
}

/// Slot table: 8 byte entries of id, block count, pointer, two flags.
fn slot_table(p: &Value, app: &[u8]) -> Result<Vec<Assignment>> {
    let (table, base) = (num(&p["app_offset"])?, num(&p["load_base"])?);
    let count = p["entries"].as_u64().context("entries")? as usize;
    let mut out = Vec::new();
    for i in 0..count {
        let e = app.get(table + 8 * i..table + 8 * i + 8).context("slot table past the end")?;
        let key = format!("{:#04x}", at(e, 0));
        let Some(slot) = p["ids"].get(&key) else { bail!("slot id {key} is not in the profile") };
        let edid_offset = (le32(e, 2) as usize).checked_sub(base).context("slot pointer below the load address")?;
        out.push(Assignment {
            edid_offset,
            port: text(&slot[0]),
            variant: text(&slot[1]),
            key: format!("slot {key}"),
            confidence: text(&p["confidence"]),
        });
    }
    Ok(out)
}

/// Pointer tables indexed by the input source number.
fn pointer_tables(p: &Value, app: &[u8]) -> Result<Vec<Assignment>> {
    let base = num(&p["load_base"])?;
    let mut out = Vec::new();
    for (n, t) in p["tables"].as_array().context("tables")?.iter().enumerate() {
        let table = num(t)?;
        for (index, port) in p["entry_ports"].as_object().context("entry_ports")? {
            let o = table + 4 * index.parse::<usize>()?;
            let pointer = le32(app.get(o..o + 4).context("table past the end")?, 0) as usize;
            let edid_offset = pointer.checked_sub(base).context("pointer below the load address")?;
            let variant = format!("table {} (setting not established)", n + 1);
            out.push(Assignment {
                edid_offset,
                port: text(port),
                variant,
                key: format!("table {} entry {index}", n + 1),
                confidence: text(&p["confidence"]),
            });
        }
    }
    Ok(out)
}

/// The profile for an application, if there is one, with its assignments.
///
/// # Errors
/// A profile that does not fit the application it names.
pub fn assignments(profiles: &str, app_sha256: &str, app: &[u8]) -> Result<Option<(Value, Vec<Assignment>)>> {
    let doc: Value = serde_json::from_str(profiles)?;
    let found = doc["profiles"]
        .as_array()
        .context("profiles")?
        .iter()
        .find(|p| p["app_sha256"].as_array().is_some_and(|a| a.iter().any(|h| h.as_str() == Some(app_sha256))));
    let Some(p) = found else { return Ok(None) };
    let list = match p["method"].as_str() {
        Some("slot-table") => slot_table(p, app)?,
        Some("pointer-tables") => pointer_tables(p, app)?,
        m => bail!("unknown profile method {m:?}"),
    };
    Ok(Some((p.clone(), list)))
}
