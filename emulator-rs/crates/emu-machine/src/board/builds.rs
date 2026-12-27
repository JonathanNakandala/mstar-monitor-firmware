//! `builds`: per-application-build overrides of a board profile (additive field of `emu.board/1`).
//!
//! One board family ships many application builds, and everything address-like (the tick handler, the tick word, the
//! hook routines, the application milestone) moves with the build while the boot code, the register table and the DMA
//! rules do not. A build lists identity checks (exact bytes of the image, usually the descriptor's CRC word, which is
//! unique per build) and overlays for `boot`, `interrupt`, `hooks`, `pm_peer`, `quirks` and `stack`. [`Board::for_image`] picks the build whose checks
//! all match and applies its overlay; an image of an unlisted build keeps the board's defaults.
//!
//! The descriptor's CRC word also covers the partition table and the partitions' places, so a copy with changed menu text
//! would no longer be found. A build can therefore name its `application` too: the place, length and CRC-32 of the
//! packed program. It matches when that program is unchanged, which is what its addresses depend on.

use super::extends::merge;
use super::json::{Obj, Res, array, hex_bytes, obj, only, req_num, text};
use super::{Board, Check};
use emu_core::{EmuError, EmuResult};
use emu_devices::crc::crc32_boot;
use serde_json::Value;

/// A per-build override.
#[derive(Clone, Debug)]
pub struct Build {
    /// Build id (`es07d03-107`), unique in the profile.
    pub id: String,
    /// All must match the image.
    pub checks: Vec<Check>,
    /// Or this part of the image is the build's program.
    pub application: Option<Region>,
    pub(crate) overlay: Value,
}

/// A part of the image known by its CRC-32 (as the boot code computes it).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Region {
    /// File offset.
    pub at: u32,
    /// Length in bytes.
    pub len: u32,
    /// CRC-32 of those bytes.
    pub crc32: u32,
}

impl Region {
    fn matches(self, image: &[u8]) -> bool {
        let start = self.at as usize;
        let part = start.checked_add(self.len as usize).and_then(|end| image.get(start..end));
        part.is_some_and(|p| crc32_boot(p) == self.crc32)
    }
}

const GROUPS: &[&str] = &["boot", "interrupt", "hooks", "pm_peer", "quirks", "stack"];

/// Removes `builds` from the merged profile and parses it.
pub(crate) fn take(merged: &mut Value) -> Res<Vec<Build>> {
    let Some(list) = merged.as_object_mut().and_then(|o| o.remove("builds")).filter(|v| !v.is_null()) else {
        return Ok(Vec::new());
    };
    let list = list.as_array().ok_or("$.builds: expected an array")?;
    let mut out: Vec<Build> = Vec::new();
    for (i, v) in list.iter().enumerate() {
        let path = format!("$.builds[{i}]");
        let o = obj(v, &path)?;
        let mut allowed = vec!["id", "checks", "application"];
        allowed.extend_from_slice(GROUPS);
        only(o, &path, &allowed)?;
        let id = text(o, "id", &path)?;
        if out.iter().any(|b| b.id == id) {
            return Err(format!("{path}.id: {id:?} listed twice"));
        }
        let checks = checks_of(o, &path)?;
        let application = region_of(o, &path)?;
        let mut overlay = Obj::new();
        for g in GROUPS {
            if let Some(v) = o.get(*g) {
                overlay.insert((*g).to_owned(), v.clone());
            }
        }
        out.push(Build { id, checks, application, overlay: Value::Object(overlay) });
    }
    Ok(out)
}

fn checks_of(o: &Obj, path: &str) -> Res<Vec<Check>> {
    let mut checks = Vec::new();
    for (i, c) in array(o, "checks", path)?.iter().enumerate() {
        let p = format!("{path}.checks[{i}]");
        let c = obj(c, &p)?;
        only(c, &p, &["at", "hex"])?;
        checks.push(Check { at: req_num(c, "at", &p)?, bytes: hex_bytes(&text(c, "hex", &p)?, &p)? });
    }
    if checks.is_empty() {
        return Err(format!("{path}.checks: at least one check"));
    }
    Ok(checks)
}

fn region_of(o: &Obj, path: &str) -> Res<Option<Region>> {
    let Some(v) = o.get("application").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let p = format!("{path}.application");
    let r = obj(v, &p)?;
    only(r, &p, &["at", "len", "crc32"])?;
    let region = Region { at: req_num(r, "at", &p)?, len: req_num(r, "len", &p)?, crc32: req_num(r, "crc32", &p)? };
    if region.len == 0 {
        return Err(format!("{p}.len: must not be 0"));
    }
    Ok(Some(region))
}

impl Board {
    /// The build of this board that `image` is (`None`: no listed build matches).
    ///
    /// # Errors
    /// `InvalidArgument` if two builds match (a profile bug).
    pub fn build_of(&self, image: &[u8]) -> EmuResult<Option<&Build>> {
        let hit = |b: &&Build| {
            b.checks.iter().all(|c| image.get(c.at as usize..c.at as usize + c.bytes.len()) == Some(c.bytes.as_slice()))
                || b.application.is_some_and(|r| r.matches(image))
        };
        let mut found = self.builds.iter().filter(hit);
        let first = found.next();
        if let Some(second) = found.next() {
            let one = first.map_or("", |b| b.id.as_str());
            return Err(EmuError::InvalidArgument(format!(
                "board {}: builds {one} and {} both match this image",
                self.id, second.id
            )));
        }
        Ok(first)
    }

    /// The profile with the overlay of `build` applied.
    ///
    /// # Errors
    /// `InvalidArgument` if the overlaid profile does not validate.
    pub fn with_build(&self, build: &Build) -> EmuResult<Self> {
        let mut v = self.raw.clone();
        let mut overlay = build.overlay.clone();
        // A board whose peer was switched off (`without_pm_peer`) stays without it.
        if self.raw.get("pm_peer").is_none()
            && let Some(o) = overlay.as_object_mut()
        {
            o.remove("pm_peer");
        }
        merge(&mut v, overlay);
        let mut out = super::parse::build(&v)
            .map_err(|e| EmuError::InvalidArgument(format!("board profile {} build {}: {e}", self.id, build.id)))?;
        out.embedded_table = self.embedded_table;
        out.in_folder = self.in_folder;
        out.base_dir.clone_from(&self.base_dir);
        out.extends.clone_from(&self.extends);
        out.builds.clone_from(&self.builds);
        out.raw.clone_from(&self.raw);
        // `Board::pm_peer` reads the merged profile, so the build's peer goes into it.
        if let (Some(top), Some(peer)) = (out.raw.as_object_mut(), v.get("pm_peer")) {
            top.insert("pm_peer".to_owned(), peer.clone());
        }
        out.build_id = Some(build.id.clone());
        Ok(out)
    }
}
