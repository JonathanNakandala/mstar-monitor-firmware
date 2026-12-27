//! What is scanned of a firmware file. For an `MStar` image: only the inflated application. The partition table is
//! read to find it; partitions are [`crate::screened`]'s business. Other files (Realtek, 8051, hub and PD images) have no such layout and are
//! scanned whole, and only when the caller says so.

use crate::bytes::sha256_hex;
use anyhow::{Context, Result};
use mstar_image::{PREFIX_LENGTH, TABLE_OFFSET_IN_PREFIX, find_table};

/// How to open a file.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// `MStar` layout: the application stream.
    Mstar,
    /// The whole file.
    Whole,
}

/// The bytes to scan.
#[derive(Debug)]
pub struct Region {
    /// `application` or `whole file`.
    pub name: &'static str,
    /// The bytes.
    pub data: Vec<u8>,
    /// SHA-256 of them (identifies the application across update images and dumps).
    pub sha256: String,
}

/// The region of `file` to scan.
///
/// # Errors
/// An `MStar` file without a partition table or with an application that does not inflate.
pub fn region(file: &[u8], kind: Kind) -> Result<Region> {
    let (name, data) = match kind {
        Kind::Whole => ("whole file", file.to_vec()),
        Kind::Mstar => {
            let table = find_table(file).context("no partition table")?;
            let start =
                table.checked_sub(TABLE_OFFSET_IN_PREFIX).context("table too close to the start")? + PREFIX_LENGTH;
            let stream = file.get(start..).context("no application stream")?;
            let (app, _) =
                emu_deflate::inflate(stream).map_err(|e| anyhow::anyhow!("application does not inflate: {e:?}"))?;
            ("application", app)
        }
    };
    let sha256 = sha256_hex(&data);
    Ok(Region { name, data, sha256 })
}
