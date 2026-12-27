//! Shared helpers of the tests on a real flash image.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{APP_ENTRY, PREFIX_ENTRY, STAGE2, ScratchFlash};
use emu_testkit::repo_file;

pub const GATES: [(u32, &str); 3] = [(STAGE2, "stage2"), (PREFIX_ENTRY, "prefix"), (APP_ENTRY, "app")];

/// The stock flash dump, or `None` when the repository has none (tests then skip).
pub fn stock_image() -> Option<Vec<u8>> {
    emu_core::dump::read_holed(&repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()
}

/// The stock image with this project's small loader (`fwtool/patches/minimal_loader.json`), or `None` without that file.
pub fn patched_image(stock: &[u8]) -> Option<Vec<u8>> {
    let manifest = std::fs::read_to_string(repo_file("fwtool/patches/minimal_loader.json")?).ok()?;
    let manifest: serde_json::Value = serde_json::from_str(&manifest).ok()?;
    let mut flash = ScratchFlash::new(stock).ok()?;
    for patch in manifest["patches"].as_array()? {
        let at = 0x3_0080 + u32::try_from(patch["offset"].as_u64()?).ok()?;
        let hex = patch["replacement"].as_str()?;
        let bytes: Option<Vec<u8>> =
            (0..hex.len() / 2).map(|i| u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).ok()).collect();
        flash.put(at, &bytes?).ok()?;
    }
    flash.stamp_boot_crc().ok()?;
    Some(flash.image().to_vec())
}

/// Reads `/proc`-free resident set size in MiB through `ps` (macOS and Linux).
pub fn rss_mib() -> Option<f64> {
    let out =
        std::process::Command::new("ps").args(["-o", "rss=", "-p", &std::process::id().to_string()]).output().ok()?;
    let kib: f64 = String::from_utf8_lossy(&out.stdout).trim().parse().ok()?;
    Some(kib / 1024.0)
}
