//! The image description of a `pm_peer` group: the masked ranges, and the one narrow exception to "a PM image is never
//! loaded unmasked".
//!
//! The exception: `pm_image.masked` may be empty only when the profile carries `pm_image.no_key_range` equal to the
//! decision id AND `pm_image.image_sha12` lists only PM bank-0 images the decision names (the Dough and the Samsung G5
//! PM images, by the 12 hex digits of the released bank-0 hash `sha256(bank 0)`). Anything else keeps the old refusal.
//! When the machine attaches the peer it hashes the bank-0 window it is about to load and refuses an image whose hash is
//! not in the profile list; the hash also picks the per-build `boot.stop_pc_by_image` entry.

use super::json::{Obj, Res, array, obj, only, opt_text, req_num};
use super::pm_peer::{Graded, Masked, PmPeer, cited_num, graded_of};
use emu_core::{EmuError, EmuResult};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fmt::Write;

/// The decision that allows an image without a key range.
pub(crate) const NO_KEY_RANGE_DECISION: &str = "reviewed-no-key-range";

/// Released bank-0 hashes (sha12) of the PM images the decision covers: Dough (`ES07DC9` and 11 other builds, `ES07D02`)
/// and Samsung G5 (1012.1, 1005.3). The decision names the images by family; identified by their hashes.
pub(crate) const NO_KEY_RANGE_IMAGES: [&str; 4] = ["614504b1b8fb", "8d0ced64085b", "8766aa9d115a", "b12c4d1e486f"];

const REFUSED: &str = "at least one range (a PM image is never loaded unmasked)";

fn is_sha12(s: &str) -> bool {
    s.len() == 12 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// The hashes the profile lists in `pm_image.image_sha12` (empty if absent).
fn listed(image: &Obj, path: &str) -> Res<Vec<String>> {
    if image.get("image_sha12").is_none_or(Value::is_null) {
        return Ok(Vec::new());
    }
    array(image, "image_sha12", path)?
        .iter()
        .enumerate()
        .map(|(i, h)| match h.as_str() {
            Some(s) if is_sha12(s) => Ok(s.to_owned()),
            _ => Err(format!("{path}.image_sha12[{i}]: 12 lowercase hex digits")),
        })
        .collect()
}

pub(super) fn masked_of(image: &Obj, path: &str) -> Res<(Vec<Masked>, Vec<String>)> {
    let list = array(image, "masked", path)?;
    let ack = opt_text(image, "no_key_range", path)?;
    let hashes = listed(image, path)?;
    if list.is_empty() {
        let Some(ack) = ack else { return Err(format!("{path}.masked: {REFUSED}")) };
        if ack != NO_KEY_RANGE_DECISION {
            return Err(format!("{path}.no_key_range: not a decision that allows an empty masked list ({ack:?})"));
        }
        if hashes.is_empty() {
            return Err(format!("{path}.image_sha12: name the PM image(s) the acknowledgement is for"));
        }
        if let Some(bad) = hashes.iter().find(|h| !NO_KEY_RANGE_IMAGES.contains(&h.as_str())) {
            return Err(format!("{path}.image_sha12: image {bad} is not covered by {NO_KEY_RANGE_DECISION}"));
        }
    } else if ack.is_some() || !hashes.is_empty() {
        return Err(format!("{path}.no_key_range: only with an empty masked list"));
    }
    let mut out = Vec::new();
    for (i, m) in list.iter().enumerate() {
        let p = format!("{path}.masked[{i}]");
        let m = obj(m, &p)?;
        only(m, &p, &["offset", "length", "grade", "evidence"])?;
        let length = req_num(m, "length", &p)?;
        if length == 0 {
            return Err(format!("{p}.length: above 0"));
        }
        out.push(Masked { offset: req_num(m, "offset", &p)?, length, why: graded_of(m, &p)? });
    }
    Ok((out, hashes))
}

/// `boot.stop_pc_by_image`: a main-loop top per PM image hash, for a board whose builds carry different PM images.
pub(super) fn stop_by_image(boot: &Obj, path: &str, hashes: &[String]) -> Res<BTreeMap<String, Graded<u32>>> {
    let mut out = BTreeMap::new();
    let Some(v) = boot.get("stop_pc_by_image").filter(|v| !v.is_null()) else { return Ok(out) };
    let p = format!("{path}.stop_pc_by_image");
    let m = obj(v, &p)?;
    for key in m.keys() {
        if !hashes.contains(key) {
            return Err(format!("{p}.{key}: not in pm_image.image_sha12"));
        }
        out.insert(key.clone(), cited_num(m, key, &p)?);
    }
    Ok(out)
}

/// The sha12 of `bank0` (the window about to be loaded), the check of an acknowledged image, and the stop address for it.
///
/// # Errors
/// `InvalidImage` if the profile acknowledges no key range and the image hash is not one the profile lists.
pub(crate) fn stop_pc_for(bank0: &[u8], p: &PmPeer) -> EmuResult<u32> {
    if !p.masked.is_empty() {
        return Ok(p.stop_pc.value);
    }
    let digest = Sha256::digest(bank0);
    let mut sha12 = String::new();
    for b in digest.iter().take(6) {
        let _ = write!(sha12, "{b:02x}");
    }
    if !p.image_sha12.contains(&sha12) || !NO_KEY_RANGE_IMAGES.contains(&sha12.as_str()) {
        return Err(EmuError::InvalidImage(format!(
            "pm_peer: PM image {sha12} is not covered by the no_key_range acknowledgement of this profile"
        )));
    }
    Ok(p.stop_pc_by_image.get(&sha12).map_or(p.stop_pc.value, |g| g.value))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn g<T>(value: T) -> Graded<T> {
        Graded { value, grade: 'I', evidence: "t".into() }
    }

    fn peer(masked: Vec<Masked>, listed: &[&str]) -> PmPeer {
        PmPeer {
            status: super::super::Status::Proposed,
            flash_offset: g(0),
            length: g(4),
            masked,
            image_sha12: listed.iter().map(|s| (*s).to_owned()).collect(),
            stop_pc_by_image: BTreeMap::new(),
            fill: g(0xffu8),
            bank1_stub: g((0, 1)),
            stop_pc: g(0x10),
            boot_limit: g(1),
            osc_hz: g(1),
            clocks_per_instruction: g(1),
            ap_per_pm: g(1),
            answers: Vec::new(),
            acks: Vec::new(),
            attach_by_default: true,
            status_codes: BTreeMap::new(),
        }
    }

    #[test]
    fn an_acknowledged_profile_refuses_an_image_whose_hash_is_not_listed() {
        // sha256 of four zero bytes starts df3f619804a9.
        let e = stop_pc_for(&[0; 4], &peer(Vec::new(), &["614504b1b8fb"])).unwrap_err();
        assert!(e.to_string().contains("df3f619804a9"), "{e}");
        let e = stop_pc_for(&[0; 4], &peer(Vec::new(), &["df3f619804a9"])).unwrap_err();
        assert!(e.to_string().contains("not covered"), "a listed hash outside the decision is refused: {e}");
    }

    #[test]
    fn a_masked_profile_is_not_hashed() {
        let m = Masked { offset: 0, length: 1, why: Graded { value: (), grade: 'C', evidence: "t".into() } };
        assert_eq!(stop_pc_for(&[0; 4], &peer(vec![m], &[])).unwrap(), 0x10);
    }
}
