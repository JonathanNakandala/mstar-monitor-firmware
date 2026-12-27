//! Saved states: a checked file around [`crate::Machine::snapshot`] for the window's save slots and the halt
//! snapshots, and for `emu restore`. Layout (little endian): `EMSTATE1`, the format number, the snapshot version, the
//! SHA-256 of the build fingerprint (the same `EMU_BUILD_FINGERPRINT` that keys the boot cache: any edit of the simulation
//! changes it, so a state of another build is refused, never restored wrong), the SHA-256 of the flash image, the board id
//! (length byte and text), `icount`, the snapshot length, the side-car length (the window keeps its OSD log there), the
//! SHA-256 of snapshot plus side-car, then the two. A state holds what the machine holds (DRAM, SRAM, registers): it is
//! derived from the vendor image and is never committed; keep it under a git-ignored folder (`.mstarfw/`).

use sha2::{Digest, Sha256};
use std::fmt::Write;

const MAGIC: &[u8; 8] = b"EMSTATE1";
const FORMAT: u32 = 1;
/// Fixed part of the header before the board id.
const FIXED: usize = 8 + 4 + 4 + 32 + 32;

/// SHA-256 of bytes.
#[must_use]
pub fn sha256(bytes: &[u8]) -> [u8; 32] {
    Sha256::digest(bytes).into()
}

/// Lower-case hex.
#[must_use]
pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}

/// The SHA-256 of this build's fingerprint (what a state is checked against).
#[must_use]
pub fn build_id() -> [u8; 32] {
    sha256(env!("EMU_BUILD_FINGERPRINT").as_bytes())
}

/// What the header says.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StateInfo {
    /// Board id the state was made on.
    pub board: String,
    /// SHA-256 of the flash image.
    pub image: [u8; 32],
    /// SHA-256 of the build fingerprint.
    pub build: [u8; 32],
    /// Instructions executed at the state.
    pub icount: u64,
    /// Snapshot length in bytes.
    pub snapshot_len: usize,
    /// Side-car length in bytes.
    pub extra_len: usize,
    start: usize,
}

fn le<const N: usize>(d: &[u8], at: usize) -> Option<[u8; N]> {
    d.get(at..at + N)?.try_into().ok()
}

/// True if `data` starts like a state file (`emu restore` tells states from bare snapshots with it).
#[must_use]
pub fn is_state(data: &[u8]) -> bool {
    data.starts_with(MAGIC)
}

/// A state file around `snapshot` (the bytes of `Machine::snapshot`) and a side-car.
#[must_use]
pub fn encode(snapshot: &[u8], board: &str, image: &[u8; 32], icount: u64, extra: &[u8]) -> Vec<u8> {
    let id = board.as_bytes().get(..board.len().min(255)).unwrap_or(&[]);
    let mut out = Vec::with_capacity(FIXED + 1 + id.len() + 32 + snapshot.len() + extra.len());
    out.extend_from_slice(MAGIC);
    out.extend_from_slice(&FORMAT.to_le_bytes());
    out.extend_from_slice(&crate::snapshot::VERSION.to_le_bytes());
    out.extend_from_slice(&build_id());
    out.extend_from_slice(image);
    out.push(id.len() as u8);
    out.extend_from_slice(id);
    out.extend_from_slice(&icount.to_le_bytes());
    out.extend_from_slice(&(snapshot.len() as u64).to_le_bytes());
    out.extend_from_slice(&(extra.len() as u64).to_le_bytes());
    let mut h = Sha256::new();
    h.update(snapshot);
    h.update(extra);
    out.extend_from_slice(&h.finalize());
    out.extend_from_slice(snapshot);
    out.extend_from_slice(extra);
    out
}

/// Reads the header (no check of the build, the image or the checksum).
///
/// # Errors
/// Not a state file, or truncated.
pub fn info(data: &[u8]) -> Result<StateInfo, String> {
    let bad = || "not a saved state (or truncated)".to_owned();
    if !is_state(data) || le::<4>(data, 8).map(u32::from_le_bytes) != Some(FORMAT) {
        return Err(bad());
    }
    let n = usize::from(*data.get(FIXED).ok_or_else(bad)?);
    let board = String::from_utf8_lossy(data.get(FIXED + 1..FIXED + 1 + n).ok_or_else(bad)?).into_owned();
    let at = FIXED + 1 + n;
    let u = |o: usize| le::<8>(data, at + o).map(u64::from_le_bytes).ok_or_else(bad);
    Ok(StateInfo {
        board,
        image: le(data, 8 + 4 + 4 + 32).ok_or_else(bad)?,
        build: le(data, 16).ok_or_else(bad)?,
        icount: u(0)?,
        snapshot_len: usize::try_from(u(8)?).map_err(|_| bad())?,
        extra_len: usize::try_from(u(16)?).map_err(|_| bad())?,
        start: at + 24 + 32,
    })
}

/// The snapshot and the side-car of a state file, after every check: format, snapshot version, the build, the board, the
/// image, the lengths and the checksum.
///
/// # Errors
/// A text naming the first check that failed (the state is refused, nothing is restored).
pub fn decode<'a>(data: &'a [u8], board: &str, image: &[u8; 32]) -> Result<(&'a [u8], &'a [u8]), String> {
    let i = info(data)?;
    if le::<4>(data, 12).map(u32::from_le_bytes) != Some(crate::snapshot::VERSION) {
        return Err("saved by another snapshot version".into());
    }
    if i.build != build_id() {
        return Err("saved by another build of the emulator (the simulation changed since)".into());
    }
    if i.board != board {
        return Err(format!("saved on board {}, this is {board}", i.board));
    }
    if &i.image != image {
        return Err("saved from another flash image".into());
    }
    let body = data.get(i.start..).ok_or("truncated")?;
    let (snapshot, extra) = body.split_at_checked(i.snapshot_len).ok_or("truncated")?;
    if extra.len() != i.extra_len {
        return Err("truncated or has trailing bytes".into());
    }
    let sum: [u8; 32] = le(data, i.start - 32).ok_or("truncated")?;
    let mut h = Sha256::new();
    h.update(snapshot);
    h.update(extra);
    if h.finalize().as_slice() != sum {
        return Err("damaged (checksum differs)".into());
    }
    Ok((snapshot, extra))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Vec<u8> {
        encode(b"snap", "dell-up2718q", &sha256(b"img"), 77, b"log")
    }

    #[test]
    fn a_state_round_trips_and_names_what_is_wrong() {
        let (img, d) = (sha256(b"img"), sample());
        assert_eq!(decode(&d, "dell-up2718q", &img), Ok((&b"snap"[..], &b"log"[..])));
        let i = info(&d).unwrap();
        assert_eq!((i.board.as_str(), i.icount, i.snapshot_len, i.extra_len), ("dell-up2718q", 77, 4, 3));
        assert!(decode(&d, "other", &img).unwrap_err().contains("board"));
        assert!(decode(&d, "dell-up2718q", &sha256(b"x")).unwrap_err().contains("image"));
        let mut bad = d.clone();
        *bad.last_mut().unwrap() ^= 1;
        assert!(decode(&bad, "dell-up2718q", &img).unwrap_err().contains("damaged"));
        let mut old = d.clone();
        old[16] ^= 1; // the build id
        assert!(decode(&old, "dell-up2718q", &img).unwrap_err().contains("build"));
        assert!(decode(&d[..d.len() - 1], "dell-up2718q", &img).is_err());
        assert!(info(b"nothing").is_err() && !is_state(b"nothing"));
    }
}
