//! Partitions that may hold EDIDs and are left unread, so the output says what is missing and why. Only the partition
//! table is looked at (`data/display-modes/unread-partitions.json`).

// Indexing a `serde_json::Value` by name gives null when the name is absent; it cannot panic.
#![allow(clippy::indexing_slicing)]

use anyhow::{Context, Result};
use mstar_image::{entries_lenient, find_table};
use serde_json::{Value, json};

const LIST: &str = include_str!("../../../data/display-modes/unread-partitions.json");

/// The listed partitions that the `MStar` image `file` of `monitor` has: id, place and reason.
///
/// # Errors
/// A list that does not parse.
pub fn partitions(file: &[u8], monitor: &str) -> Result<Vec<Value>> {
    let list: Value = serde_json::from_str(LIST)?;
    let entries = find_table(file).ok().and_then(|at| entries_lenient(file, at)).unwrap_or_default();
    let mut out = Vec::new();
    for p in list["partitions"].as_array().context("partitions")? {
        let id = p["id"].as_str().context("id")?;
        let number = u16::from_str_radix(id, 16)?;
        for e in entries.iter().filter(|e| e.ident == number) {
            let reason = p["monitors"][monitor].as_str().or(p["default"].as_str());
            out.push(json!({"partition": id, "flash_offset": e.address, "length": e.length, "reason": reason}));
        }
    }
    Ok(out)
}
