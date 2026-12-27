//! A patch list for `python -m fwtool build`, which applies its own gates to it.

use sha2::{Digest, Sha256};
use std::fmt::Write as _;

fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}

/// The manifest that turns partition `0880` content `old` into `new` (equal lengths) on the image `flash`.
/// `None` if the two contents are the same.
#[must_use]
pub fn manifest(flash: &[u8], old: &[u8], new: &[u8]) -> Option<serde_json::Value> {
    let start = old.iter().zip(new).position(|(a, b)| a != b)?;
    let end = old.len() - old.iter().rev().zip(new.iter().rev()).position(|(a, b)| a != b)?;
    Some(serde_json::json!({
        "name": "boot_logo",
        "description": "replace the boot-logo frames (partition 0880)",
        "base_sha256": hex(&Sha256::digest(flash)),
        "patches": [{
            "target": "partition:0880",
            "note": "changed bytes of the frame container",
            "offset": start,
            "length": end - start,
            "expected_sha256": hex(&Sha256::digest(old.get(start..end)?)),
            "replacement": hex(new.get(start..end)?),
        }],
    }))
}
