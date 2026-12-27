//! The cache directory: where it is, the checked file format, atomic writes, least-recently-used eviction.
//!
//! One file per key, `<key hex>.emsc`: `EMCACHE1`, the format number, the key (32 bytes), the payload length (u64), the
//! payload's SHA-256, then the payload (a [`crate::Machine::snapshot`]). A read checks all of it; a file that fails any
//! check is a miss and is deleted. A write goes to a unique temporary name in the same directory and is renamed into
//! place, so a reader sees the old file, no file, or the whole new one, never half of one. Writers need no lock for
//! correctness: two processes that boot the same key both write, the later rename wins, the bytes are the same. The
//! advisory claim in `flight.rs` only keeps them from booting at the same time.

use sha2::{Digest, Sha256};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, SystemTime};

const MAGIC: &[u8; 8] = b"EMCACHE1";
/// The file layout number; part of the check, not of the key (the key has the snapshot version).
pub(super) const FORMAT: u32 = 1;
const HEADER: usize = 8 + 4 + 32 + 8 + 32;
const EXTENSION: &str = "emsc";
const REFUSED: &str = "emsr";
const TEMP_PREFIX: &str = ".tmp-";
/// A temporary file (or `.lock` claim, see `flight.rs`) older than this belongs to a writer that died.
const TEMP_MAX_AGE: Duration = Duration::from_secs(3600);

/// The directory from `EMU_CACHE_DIR`, else `.emu-cache/` at the repository root this crate was built in (only if that
/// root is still there). `None`: no safe place, so no cache.
pub(super) fn default_dir() -> Option<PathBuf> {
    if let Some(dir) = std::env::var_os("EMU_CACHE_DIR").filter(|d| !d.is_empty()) {
        return Some(PathBuf::from(dir));
    }
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..").join("..");
    let root = root.canonicalize().ok()?;
    root.join("emulator-rs/Cargo.toml").is_file().then(|| root.join(".emu-cache"))
}

fn sha(bytes: &[u8]) -> [u8; 32] {
    Sha256::digest(bytes).into()
}

/// The path of a key's file.
pub(super) fn path_of(dir: &Path, key: &[u8; 32]) -> PathBuf {
    dir.join(format!("{}.{EXTENSION}", super::key::hex(key)))
}

/// True if a key was found not to restore faithfully (see `Cache::boot`): such a boot is never cached by this build.
pub(super) fn refused(dir: &Path, key: &[u8; 32]) -> bool {
    dir.join(format!("{}.{REFUSED}", super::key::hex(key))).is_file()
}

/// Records that a key does not restore faithfully (best effort).
pub(super) fn refuse(dir: &Path, key: &[u8; 32]) {
    let text = "the snapshot of this boot did not run on like the boot did: not cached (see docs/snapshot_cache.md)\n";
    let _ = std::fs::create_dir_all(dir)
        .and_then(|()| std::fs::write(dir.join(format!("{}.{REFUSED}", super::key::hex(key))), text));
}

/// The payload of a key's file, or `None` for no file or one that fails a check (that one is removed).
pub(super) fn read(dir: &Path, key: &[u8; 32]) -> Option<Vec<u8>> {
    let path = path_of(dir, key);
    let data = emu_core::dump::read(&path).ok()?;
    let payload = check(&data, key);
    if payload.is_none() {
        let _ = std::fs::remove_file(&path);
    } else if let Ok(file) = std::fs::File::options().write(true).open(&path) {
        let _ = file.set_modified(SystemTime::now()); // least recently used
    }
    payload.map(<[u8]>::to_vec)
}

/// The payload of a whole file if the header, the key, the length and the checksum all agree.
pub(super) fn check<'a>(data: &'a [u8], key: &[u8; 32]) -> Option<&'a [u8]> {
    let (head, payload) = data.split_at_checked(HEADER)?;
    let format = u32::from_le_bytes(head.get(8..12)?.try_into().ok()?);
    let len = u64::from_le_bytes(head.get(44..52)?.try_into().ok()?);
    let ok = head.get(..8)? == MAGIC
        && format == FORMAT
        && head.get(12..44)? == key
        && usize::try_from(len).ok()? == payload.len()
        && head.get(52..84)? == sha(payload);
    ok.then_some(payload)
}

/// The bytes of a file holding `payload` for `key`.
pub(super) fn encode(key: &[u8; 32], payload: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(HEADER + payload.len());
    out.extend_from_slice(MAGIC);
    out.extend_from_slice(&FORMAT.to_le_bytes());
    out.extend_from_slice(key);
    out.extend_from_slice(&(payload.len() as u64).to_le_bytes());
    out.extend_from_slice(&sha(payload));
    out.extend_from_slice(payload);
    out
}

/// Writes a key's file atomically, then evicts down to `cap` bytes (never the file just written).
///
/// # Errors
/// Any I/O error; callers ignore it (a cache that cannot be written is a cache that always misses).
pub(super) fn write(dir: &Path, key: &[u8; 32], payload: &[u8], cap: u64) -> std::io::Result<()> {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    std::fs::create_dir_all(dir)?;
    let guard = dir.join(".gitignore");
    if !guard.exists() {
        std::fs::write(&guard, "# snapshots derive from vendor firmware: never commit\n*\n")?;
    }
    let nonce = COUNTER.fetch_add(1, Ordering::Relaxed);
    let temp = dir.join(format!("{TEMP_PREFIX}{}-{nonce}", std::process::id()));
    let mut file = std::fs::File::create(&temp)?;
    let result = file.write_all(&encode(key, payload)).and_then(|()| file.flush());
    drop(file);
    let target = path_of(dir, key);
    let result = result.and_then(|()| std::fs::rename(&temp, &target));
    if result.is_err() {
        let _ = std::fs::remove_file(&temp);
    }
    result?;
    evict(dir, cap, &target);
    Ok(())
}

/// Deletes the least recently used files (by modification time) until the total is at most `cap`, and temporary
/// files of dead writers. `keep` is never deleted.
pub(super) fn evict(dir: &Path, cap: u64, keep: &Path) {
    let Ok(read) = std::fs::read_dir(dir) else { return };
    let mut files = Vec::new();
    for entry in read.flatten() {
        let path = entry.path();
        let Ok(meta) = entry.metadata() else { continue };
        let modified = meta.modified().unwrap_or(SystemTime::UNIX_EPOCH);
        let name = entry.file_name().to_string_lossy().into_owned();
        if name.starts_with(TEMP_PREFIX) || path.extension().is_some_and(|e| e == "lock") {
            if modified.elapsed().is_ok_and(|age| age > TEMP_MAX_AGE) {
                let _ = std::fs::remove_file(&path);
            }
        } else if path.extension().is_some_and(|e| e == EXTENSION || e == REFUSED) {
            files.push((modified, meta.len(), path));
        }
    }
    let mut total: u64 = files.iter().map(|f| f.1).sum();
    files.sort();
    for (_, size, path) in files {
        if total <= cap {
            break;
        }
        if path != keep && std::fs::remove_file(&path).is_ok() {
            total -= size;
        }
    }
}
