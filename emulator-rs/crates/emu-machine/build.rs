//! Build fingerprint for the boot snapshot cache (`docs/snapshot_cache.md`): a SHA-256 over the source of every crate
//! that decides what a boot computes, plus the embedded data. It becomes `EMU_BUILD_FINGERPRINT`, part of every cache
//! key, so a snapshot made by other emulator code is never restored. Any edit to those files changes it (safe, not tight).

use sha2::{Digest, Sha256};
use std::fmt::Write;
use std::path::{Path, PathBuf};

const INPUTS: [&str; 9] = [
    "crates/emu-core",
    "crates/emu-bus",
    "crates/emu-aeon-decode",
    "crates/emu-aeon-exec",
    "crates/emu-devices",
    "crates/emu-i8051",
    "crates/mstar-image",
    "crates/emu-machine",
    "data",
];

fn collect(dir: &Path, out: &mut Vec<PathBuf>) {
    let Ok(read) = std::fs::read_dir(dir) else { return };
    for entry in read.flatten() {
        let path = entry.path();
        if path.is_dir() {
            if path.file_name().is_some_and(|n| n == "tests" || n == "target") {
                continue;
            }
            collect(&path, out);
        } else if !path.to_string_lossy().ends_with(".source.json") {
            // Source-map sidecars (`emu.source-map/1`) never influence a boot, so they stay out of the fingerprint.
            out.push(path);
        }
    }
}

fn main() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let mut files = Vec::new();
    for input in INPUTS {
        let dir = root.join(input);
        println!("cargo:rerun-if-changed={}", dir.display());
        collect(&dir, &mut files);
    }
    files.sort();
    let mut hasher = Sha256::new();
    for file in &files {
        let relative = file.strip_prefix(&root).unwrap_or(file);
        hasher.update(relative.to_string_lossy().as_bytes());
        hasher.update(std::fs::read(file).unwrap_or_default());
    }
    let hex = hasher.finalize().iter().fold(String::new(), |mut out, b| {
        let _ = write!(out, "{b:02x}");
        out
    });
    println!("cargo:rustc-env=EMU_BUILD_FINGERPRINT={hex}");
}
