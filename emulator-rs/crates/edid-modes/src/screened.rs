//! EDIDs in a partition that was released for that purpose only (`data/display-modes/screened-partitions.json`). The
//! listed runs are never searched. Of the rest only blocks that look like an EDID and sum to zero are decoded, and
//! nothing else is kept or reported but counts.

// Indexing a `serde_json::Value` by name gives null when the name is absent; it cannot panic.
#![allow(clippy::indexing_slicing)]

use crate::base::MAGIC;
use crate::edid::{self, Edid};
use anyhow::{Context, Result};
use mstar_image::{entries_lenient, find_table};
use serde_json::Value;
use std::ops::Range;

const LIST: &str = include_str!("../../../data/display-modes/screened-partitions.json");

/// Extension tags read after a base block: CTA-861, `DisplayID`, block map.
const EXTENSIONS: [u8; 3] = [0x02, 0x70, 0xF0];

/// What one released partition gave. Offsets of the EDIDs are from the partition start.
#[derive(Debug)]
pub struct Screened {
    /// Partition id as four hex digits.
    pub partition: String,
    /// Where it lies in the file.
    pub flash_offset: usize,
    /// Its length.
    pub length: usize,
    /// The runs left out, as offset and length.
    pub excluded: Vec<(usize, usize)>,
    /// The EDIDs found.
    pub edids: Vec<Edid>,
}

/// The parts of `0..length` outside the `excluded` runs.
#[must_use]
pub fn allowed(length: usize, excluded: &[(usize, usize)]) -> Vec<Range<usize>> {
    let mut runs = excluded.to_vec();
    runs.sort_unstable();
    let (mut out, mut from) = (Vec::new(), 0);
    for (at, len) in runs {
        if at.min(length) > from {
            out.push(from..at.min(length));
        }
        from = from.max(at.saturating_add(len));
    }
    if length > from {
        out.push(from..length);
    }
    out
}

fn block(part: &[u8], at: usize) -> Option<&[u8]> {
    part.get(at..at.checked_add(128)?).filter(|b| b.iter().fold(0u8, |a, c| a.wrapping_add(*c)) == 0)
}

/// Every EDID that lies wholly inside one allowed part of `partition`. Extensions stop at the first block that is not a
/// known kind with a good checksum.
#[must_use]
pub fn find(partition: &[u8], excluded: &[(usize, usize)]) -> Vec<Edid> {
    let mut out = Vec::new();
    for span in allowed(partition.len(), excluded) {
        let start = span.start;
        let Some(part) = partition.get(span) else { continue };
        for (at, head) in part.windows(MAGIC.len()).enumerate() {
            if head != MAGIC {
                continue;
            }
            let Some(first) = block(part, at) else { continue };
            let announced = usize::from(first.get(126).copied().unwrap_or(0));
            let good = (1..=announced)
                .take_while(|i| {
                    block(part, at + 128 * i).is_some_and(|b| b.first().is_some_and(|t| EXTENSIONS.contains(t)))
                })
                .count();
            out.extend(part.get(at..at + 128 * (1 + good)).and_then(|b| edid::decode(b, start + at)));
        }
    }
    out
}

/// The released partitions of the `MStar` image `file` named `name`; empty for every image that is not listed.
///
/// # Errors
/// A list that does not parse, or a listed image whose partition is missing or has another length.
pub fn partitions(file: &[u8], name: &str) -> Result<Vec<Screened>> {
    let list: Value = serde_json::from_str(LIST)?;
    let id = list["partition"].as_str().context("partition")?;
    let layouts = list["layouts"].as_array().context("layouts")?;
    let Some(layout) =
        layouts.iter().find(|l| l["images"].as_array().is_some_and(|i| i.iter().any(|n| n.as_str() == Some(name))))
    else {
        return Ok(Vec::new());
    };
    let number = u16::from_str_radix(id, 16)?;
    let entries = find_table(file).ok().and_then(|at| entries_lenient(file, at)).context("no partition table")?;
    let entry = entries.iter().find(|e| e.ident == number).with_context(|| format!("{name}: no partition {id}"))?;
    let (flash_offset, length) = (entry.address as usize, entry.length as usize);
    anyhow::ensure!(layout["length"].as_u64() == Some(length as u64), "{name}: partition {id} has another length");
    let data = file.get(flash_offset..flash_offset + length).context("partition outside the file")?;
    let excluded: Vec<(usize, usize)> = serde_json::from_value(layout["excluded"].clone())?;
    let edids = find(data, &excluded);
    Ok(vec![Screened { partition: id.to_owned(), flash_offset, length, excluded, edids }])
}
