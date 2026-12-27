//! `quirks`: the per-board deviations from the general model, like a game emulator's per-game settings (additive field
//! of `emu.board/1`).
//!
//! Four kinds. `ram_patch` changes bytes of **emulated RAM** when execution first arrives at the patched address, only
//! if the bytes there are exactly `expect`; it is printed to stderr and recorded in `Machine::quirk_log`. `ram_write` is
//! the same guarded change of RAM at another `address` (a variable, say), made once, when execution arrives at `at`.
//! `osd_start` changes nothing on the machine: it names the key presses a front end (the window, `emu serve`) makes once
//! after the boot so that the board's menu can be shown, and it must be labelled where it is applied.
//! `note` records a known quirk and does nothing. A flash image, dump or file is never written, and no signature or checksum is forged or
//! recomputed: a patch can only name a RAM address, and the store goes through the emulated bus, which refuses flash.
//! Quirks describe one board's code, so an `extends` child does not inherit them.

use super::Status;
use super::json::{Obj, Res, array, hex_bytes, obj, only, req_num, status, text};
use std::collections::BTreeMap;

/// The emulator's RAM view ends here; registers, flash window and SRAM are above it.
const RAM_END: u64 = 0x1000_0000;
/// Longest patch accepted: a quirk skips or redirects, it does not carry code.
const MAX_PATCH: usize = 16;

/// One recorded quirk.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Quirk {
    /// Unique in the profile.
    pub id: String,
    /// Why it exists and what established it.
    pub evidence: String,
    /// The RAM patch; `None` for a note.
    pub patch: Option<RamPatch>,
    /// The start-up key presses of an `osd_start` quirk.
    pub start: Option<OsdStart>,
}

/// What a front end does once, around the boot, before it shows a board's menu (key events only).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OsdStart {
    /// Event posted before the first instruction (no key held).
    pub power_on: String,
    /// Ticks to run after the boot before the first press.
    pub settle_ticks: u32,
    /// Ticks a key is down.
    pub hold_ticks: u32,
    /// Ticks after each release.
    pub gap_ticks: u32,
    /// Key names (`key_press_NAME` events), in order.
    pub keys: Vec<String>,
}

/// A guarded patch of emulated RAM.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RamPatch {
    /// The patch is applied when the pc first gets here.
    pub at: u32,
    /// RAM address of the bytes: `at` for a `ram_patch`, the `address` of a `ram_write`.
    pub target: u32,
    /// A `ram_write` acts once; a `ram_patch` again whenever the old bytes are back.
    pub once: bool,
    /// The bytes that must be there.
    pub expect: Vec<u8>,
    /// The bytes written over them (same length).
    pub replace: Vec<u8>,
}

pub(super) fn quirks_of(top: &Obj, statuses: &mut BTreeMap<String, Status>) -> Res<Vec<Quirk>> {
    let Some(v) = top.get("quirks").filter(|v| !v.is_null()) else {
        return Ok(Vec::new());
    };
    let group = obj(v, "$.quirks")?;
    only(group, "$.quirks", &["status", "entries"])?;
    statuses.insert("quirks".to_owned(), status(group, "$.quirks")?);
    let mut out: Vec<Quirk> = Vec::new();
    for (i, e) in array(group, "entries", "$.quirks")?.iter().enumerate() {
        let path = format!("$.quirks.entries[{i}]");
        let o = obj(e, &path)?;
        let id = text(o, "id", &path)?;
        if out.iter().any(|q| q.id == id) {
            return Err(format!("{path}.id: {id:?} listed twice"));
        }
        let mut start = None;
        let ram = match text(o, "kind", &path)?.as_str() {
            "note" => {
                only(o, &path, &["id", "kind", "evidence"])?;
                None
            }
            "ram_patch" => {
                only(o, &path, &["id", "kind", "evidence", "at", "expect", "replace"])?;
                Some(patch_of(o, &path, false)?)
            }
            "ram_write" => {
                only(o, &path, &["id", "kind", "evidence", "at", "address", "expect", "replace"])?;
                Some(patch_of(o, &path, true)?)
            }
            "osd_start" => {
                start = Some(start_of(o, &path)?);
                None
            }
            other => {
                let kinds = "\"ram_patch\", \"ram_write\", \"osd_start\" or \"note\"";
                return Err(format!("{path}.kind: {kinds}, not {other:?}"));
            }
        };
        out.push(Quirk { id, evidence: text(o, "evidence", &path)?, patch: ram, start });
    }
    Ok(out)
}

fn start_of(o: &Obj, path: &str) -> Res<OsdStart> {
    only(o, path, &["id", "kind", "evidence", "power_on", "settle_ticks", "hold_ticks", "gap_ticks", "keys"])?;
    let keys = array(o, "keys", path)?
        .iter()
        .map(|k| k.as_str().map(str::to_owned).ok_or_else(|| format!("{path}.keys: expected key names")))
        .collect::<Res<Vec<_>>>()?;
    let ticks = |key: &str| match req_num(o, key, path)? {
        n @ 1..=1_000_000 => Ok(n),
        n => Err(format!("{path}.{key}: 1 to 1000000 ticks, not {n}")),
    };
    if keys.len() > 16 {
        return Err(format!("{path}.keys: at most 16 presses"));
    }
    Ok(OsdStart {
        power_on: text(o, "power_on", path)?,
        settle_ticks: ticks("settle_ticks")?,
        hold_ticks: ticks("hold_ticks")?,
        gap_ticks: ticks("gap_ticks")?,
        keys,
    })
}

fn patch_of(o: &Obj, path: &str, once: bool) -> Res<RamPatch> {
    let at = req_num(o, "at", path)?;
    let key = if once { "address" } else { "at" };
    let target = req_num(o, key, path)?;
    let expect = hex_bytes(&text(o, "expect", path)?, path)?;
    let replace = hex_bytes(&text(o, "replace", path)?, path)?;
    if expect.is_empty() || expect.len() > MAX_PATCH || expect.len() != replace.len() {
        return Err(format!("{path}: expect and replace must be the same length, 1 to {MAX_PATCH} bytes"));
    }
    for (key, address) in [("at", at), (key, target)] {
        if u64::from(address) + expect.len() as u64 > RAM_END {
            return Err(format!("{path}.{key}: inside the 256 MiB of RAM"));
        }
    }
    Ok(RamPatch { at, target, once, expect, replace })
}
